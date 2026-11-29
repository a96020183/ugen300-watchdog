"""Minimal example: Whisper + an LLM on a UGen300, with a CPU spare. Run from the repo root:
    python examples/speech_and_llm.py
Replace the CPU spare with your own models; method names must match the chip object's."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ugen300_watchdog import ChipProcess, Supervisor, Watch  # noqa: E402


class OnChip:
    """Built inside the child process. Everything that touches the stick lives here."""

    def __init__(self, whisper_hef, llm_hef):
        from hailo_platform import VDevice
        from hailo_platform.genai import LLM, Speech2Text, Speech2TextTask
        params = VDevice.create_params()
        params.group_id = 'SHARED'
        self.vdevice = VDevice(params)
        self.stt, self.llm, self.task = Speech2Text(self.vdevice, whisper_hef), LLM(self.vdevice, llm_hef), Speech2TextTask.TRANSCRIBE

    def transcribe(self, samples, language='zh'):
        segs = self.stt.generate_all_segments(audio_data=samples, task=self.task, language=language)
        return ''.join(s.text for s in segs)

    def label(self, text):
        self.llm.clear_context()
        return self.llm.generate_all(prompt=[{'role': 'user', 'content': text}], max_generated_tokens=8)

    def release(self):  # normal release: on our UGen300 the next open was fastest after it
        self.llm.release()
        self.stt.release()
        self.vdevice.release()


def build(whisper_hef, llm_hef):
    return OnChip(whisper_hef, llm_hef)


class OnCpu:
    def transcribe(self, samples, language='zh'):
        return ''  # your CPU Whisper / Paraformer here

    def label(self, text):
        return 'OTHER'  # your CPU LLM or rules here


if __name__ == '__main__':
    import numpy as np
    hefs = {'whisper_hef': 'models/Whisper-Base.hef', 'llm_hef': 'models/Qwen2.5-1.5B-Instruct.hef'}
    make = lambda: ChipProcess('speech_and_llm:build', hefs, budgets={'transcribe': 8, 'label': 10})  # noqa: E731
    sup = Supervisor(make(), OnCpu, remake=make, hedge_s={'transcribe': 3.0, 'label': 3.5})
    watch = Watch(sup)
    print(sup.call('transcribe', np.zeros(16000, dtype='<f4')))
    print(sup.call('label', 'No thanks, goodbye.'))
    print(sup.health(), watch.summary())
    sup.release()
