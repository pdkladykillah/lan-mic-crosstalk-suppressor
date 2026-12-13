"""Real-time path: physical mic -> SmartGate -> virtual cable.

The stream callback only does numpy work on preallocated buffers and reads or
writes lock-free shared state. No logging, sockets or locks in there.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from . import i18n
from .constants import SILENCE_DB
from .dsp_gate import GateState, SmartGate, rms_db

VIRTUAL_CABLE_HINT = "CABLE Input"
REFERENCE_BLOCK = 480  # the reference canceller works on 10 ms blocks at 48 kHz


class AudioDeviceError(RuntimeError):
    """`code` and `params` let the GUI translate the message; str() is English."""

    def __init__(self, code: str, **params) -> None:
        self.code, self.params = code, params
        super().__init__(i18n.text("en", code, **params))


@dataclass(frozen=True)
class DeviceInfo:
    index: int
    name: str
    channels: int
    sample_rate: float


def _sounddevice():
    import sounddevice  # imported lazily: PortAudio is only needed to run audio

    return sounddevice


def _host_api(sd) -> dict | None:
    """WASAPI on Windows (lowest latency in shared mode); otherwise the default."""
    apis = sd.query_hostapis()
    if sys.platform == "win32":
        for api in apis:
            if "WASAPI" in api["name"]:
                return api
    return apis[sd.default.hostapi] if apis else None


def list_devices() -> tuple[list[DeviceInfo], list[DeviceInfo], int | None]:
    """Return (inputs, outputs, default_input_index) for the chosen host API."""
    sd = _sounddevice()
    api = _host_api(sd)
    if api is None:
        return [], [], None
    inputs, outputs = [], []
    for index in api["devices"]:
        dev = sd.query_devices(index)
        if dev["max_input_channels"] > 0:
            inputs.append(
                DeviceInfo(index, dev["name"], dev["max_input_channels"], dev["default_samplerate"])
            )
        if dev["max_output_channels"] > 0:
            outputs.append(
                DeviceInfo(index, dev["name"], dev["max_output_channels"], dev["default_samplerate"])
            )
    default_input = api["default_input_device"]
    return inputs, outputs, default_input if default_input >= 0 else None


def rescan_devices() -> None:
    """Make PortAudio enumerate devices again (it caches the list at start-up).

    Every stream must be closed first.
    """
    sd = _sounddevice()
    sd._terminate()
    sd._initialize()


def find_device(devices: list[DeviceInfo], name: str) -> DeviceInfo | None:
    """Exact name match first, then case-insensitive substring."""
    for dev in devices:
        if dev.name == name:
            return dev
    needle = name.lower()
    for dev in devices:
        if needle in dev.name.lower():
            return dev
    return None


def is_virtual_cable(name: str | None) -> bool:
    """True for VB-CABLE's playback end, the only output that is safe by default."""
    return bool(name) and VIRTUAL_CABLE_HINT.lower() in name.lower()


def pick_input(devices: list[DeviceInfo], name: str | None, default_index: int | None) -> DeviceInfo:
    if name:
        dev = find_device(devices, name)
        if dev is None:
            raise AudioDeviceError("audio.input_not_found", name=name)
        return dev
    for dev in devices:
        if dev.index == default_index:
            return dev
    if devices:
        return devices[0]
    raise AudioDeviceError("audio.no_input")


def pick_output(devices: list[DeviceInfo], name: str | None) -> DeviceInfo:
    """Resolve the output device.

    With no name configured only a virtual cable is acceptable. Falling back
    to the default output would play the microphone through the speakers and
    feed back into it.
    """
    dev = find_device(devices, name or VIRTUAL_CABLE_HINT)
    if dev is not None:
        return dev
    if name:
        raise AudioDeviceError("audio.output_not_found", name=name)
    raise AudioDeviceError("audio.no_cable", hint=VIRTUAL_CABLE_HINT)


class AudioEngine:
    def __init__(self, gate: SmartGate, link=None) -> None:
        self._gate = gate
        self._link = link
        # Experimental reference cancellation (crosstalk_cancel.ReferencePath),
        # swapped in and out by AppController; None while the option is off.
        self.reference = None
        self.recorder = None  # level_recorder.LevelRecorder while recording diagnostics
        self._stream = None
        self._out_channels = 1
        self.xruns = 0
        self.last_error: str | None = None
        self.input_name = ""
        self.output_name = ""

    @property
    def running(self) -> bool:
        return self._stream is not None and self._stream.active

    @property
    def latency_ms(self) -> tuple[float, float]:
        """(input, output) latency reported by PortAudio, in milliseconds."""
        if self._stream is None:
            return (0.0, 0.0)
        lat_in, lat_out = self._stream.latency
        return (lat_in * 1000.0, lat_out * 1000.0)

    def start(self, cfg) -> None:
        if self.running:
            return
        self.stop()  # clear a stream that died (e.g. device unplugged)
        sd = _sounddevice()
        inputs, outputs, default_input = list_devices()
        dev_in = pick_input(inputs, cfg.input_device, default_input)
        dev_out = pick_output(outputs, cfg.output_device)

        extra = None
        if sys.platform == "win32":
            # Shared mode. auto_convert lets WASAPI resample when a device's
            # mix format is not 48 kHz instead of failing to open.
            extra = sd.WasapiSettings(auto_convert=True)

        self._out_channels = min(2, dev_out.channels)
        self.xruns = 0
        self.last_error = None
        try:
            stream = sd.Stream(
                samplerate=cfg.sample_rate,
                blocksize=cfg.block_size,
                device=(dev_in.index, dev_out.index),
                channels=(1, self._out_channels),
                dtype="float32",
                latency="low",
                extra_settings=extra,
                callback=self._callback,
            )
            stream.start()
        except sd.PortAudioError as exc:
            reason = str(exc).splitlines()[0][:120] if str(exc) else type(exc).__name__
            raise AudioDeviceError(
                "audio.open_failed", input=dev_in.name, output=dev_out.name, reason=reason
            ) from exc
        self._stream = stream
        self.input_name = dev_in.name
        self.output_name = dev_out.name

    def stop(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()

    def _callback(self, indata, outdata, frames, time_info, status) -> None:
        if status:
            self.xruns += 1
        try:
            link = self._link
            remote_db = link.remote_db() if link is not None else SILENCE_DB
            gate = self._gate
            raw = indata[:, 0]
            mic = raw
            reference = self.reference
            referenced = reference is not None and link is not None and frames == REFERENCE_BLOCK
            if referenced:
                link.audio_out.push(raw)  # raw microphone for the other PC
                # Learn only while the gate says the neighbour talks alone.
                learn = gate.snapshot.state is GateState.CROSSTALK
                mic = reference.process(raw, link.jitter, learn)
            out = gate.process(mic, remote_db)
            recorder = self.recorder
            if recorder is not None:
                snap = gate.snapshot
                recorder.add(snap.local_db, snap.remote_db, int(snap.state), snap.gain)
            outdata[:, 0] = out
            if self._out_channels > 1:
                outdata[:, 1] = out
            if link is not None:
                # The peer's gate needs this microphone's level as it is now:
                # with the reference on, the gate sees a delayed, cleaned copy.
                link.mailbox.push(rms_db(raw) if referenced else gate.snapshot.local_db)
        except Exception as exc:  # never let an exception kill the stream
            outdata.fill(0.0)
            self.last_error = repr(exc)
