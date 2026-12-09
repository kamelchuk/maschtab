# usage: python3 stt.py file.raw  -> prints transcript (Ukrainian)
import sys, os, subprocess, numpy as np
from faster_whisper import WhisperModel
raw = open(sys.argv[1], 'rb').read()
pcm = subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', 'pipe:0', '-ac', '1', '-ar', '16000', '-f', 's16le', 'pipe:1'], input=raw, capture_output=True, timeout=60).stdout
audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
m = WhisperModel('small', device='cpu', compute_type='int8', download_root=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'whisper_models'))
segs, _ = m.transcribe(audio, language='uk', beam_size=1)
print(' '.join(s.text for s in segs).strip())
