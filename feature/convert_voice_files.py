import subprocess
from pathlib import Path

import imageio_ffmpeg

folder = Path(__file__).resolve().parent / "audio_prompts"
wave_folder = folder / "wav"
mp3_folder = folder / "mp3"
mp3_folder.mkdir(parents=True, exist_ok=True)

files = sorted(wave_folder.glob("*.wav"))

if not files:
    raise SystemExit("생성된 음성 파일이 없습니다.")

converter = imageio_ffmpeg.get_ffmpeg_exe()

for source in files:
    destination = mp3_folder / (source.stem + ".mp3")

    result = subprocess.run(
        [
            converter,
            "-y",
            "-hide_banner",
            "-loglevel", "error",
            "-i", str(source),
            "-ac", "1",
            "-ar", "44100",
            "-codec:a", "libmp3lame",
            "-b:a", "128k",
            str(destination),
        ],
        capture_output=True,
    )

    if result.returncode != 0:
        raise SystemExit(f"음원 변환 실패: {source.name}")

    print(f"[음원 완성] {destination.name}")

print("\n저장 위치:", mp3_folder)
print("기존 음악 파일 세 개는 별도로 유지해주세요.")
