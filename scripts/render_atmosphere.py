"""Render an original silent water loop. Requires NumPy, Pillow, and ffmpeg."""
import argparse
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--poster-only', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    output = root / 'assets' / 'media'
    output.mkdir(parents=True, exist_ok=True)
    width, height, fps, seconds = 864, 486, 20, 8
    horizontal, vertical = np.meshgrid(np.linspace(-2.2, 2.2, width, dtype=np.float32), np.linspace(0, 1, height, dtype=np.float32))
    surface_x = horizontal * (1.2 + (1 - vertical) * .75)
    surface_y = 2.7 / (.38 + vertical * .60)
    random = np.random.default_rng(128)
    waves = []
    for index in range(18):
        frequency = random.uniform(3, 35)
        direction = random.uniform(-.7, .7)
        wave_x = math.sin(direction) * frequency
        wave_y = math.cos(direction) * frequency
        amplitude = random.uniform(.025, .065) / frequency
        phase = surface_x * wave_x + surface_y * wave_y + random.uniform(0, math.tau)
        waves.append((phase, wave_x * amplitude, wave_y * amplitude, int(random.integers(1, 4))))
    grain = random.uniform(-.8, .8, (height, width, 1)).astype(np.float32)

    def frame(instant):
        slope_x = np.zeros_like(horizontal)
        slope_y = np.zeros_like(horizontal)
        for phase, amplitude_x, amplitude_y, speed in waves:
            ripple = np.cos(phase + instant * math.tau / seconds * speed)
            slope_x += ripple * amplitude_x
            slope_y += ripple * amplitude_y
        normal_x, normal_y = -slope_x * 3.8, -slope_y * 2.9
        normal_z = np.ones_like(horizontal)
        magnitude = np.sqrt(normal_x ** 2 + normal_y ** 2 + 1)
        normal_x /= magnitude
        normal_y /= magnitude
        normal_z /= magnitude
        facing = normal_y * -.64 + normal_z * .768
        reflected_x = 2 * facing * normal_x
        reflected_y = 2 * facing * normal_y + .64
        sky = np.exp(-((reflected_y - .55) / .65) ** 2)
        silver = np.exp(-((reflected_x + .14) / .11) ** 2 - ((reflected_y - .92) / .25) ** 2)
        gold = np.exp(-((reflected_x - .30) / .085) ** 2 - ((reflected_y - .30) / .60) ** 2)
        turquoise = np.exp(-((reflected_x + .32) / .28) ** 2 - ((reflected_y - .30) / .70) ** 2)
        color = np.empty((height, width, 3), dtype=np.float32)
        color[:] = [5, 17, 23]
        color += sky[..., None] * np.array([8, 17, 20])
        color += turquoise[..., None] * np.array([7, 27, 29])
        color += silver[..., None] * np.array([95, 112, 112])
        color += gold[..., None] * np.array([97, 68, 33])
        vignette = 1 - .28 * np.clip((horizontal / 2.6) ** 2 + ((vertical - .5) / .9) ** 2, 0, 1)
        color *= vignette[..., None]
        color += grain
        return np.clip(color, 0, 255).astype(np.uint8)

    Image.fromarray(frame(0)).save(output / 'water-still.webp', quality=87)
    if args.poster_only:
        print('Rendered original water poster.')
        return
    command = ['ffmpeg', '-v', 'error', '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{width}x{height}', '-r', str(fps), '-i', '-', '-an', '-c:v', 'libx264', '-preset', 'medium', '-crf', '24', '-threads', '1', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-y', str(output / 'water-loop.mp4')]
    flags = subprocess.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == 'win32' else 0
    process = subprocess.Popen(command, stdin=subprocess.PIPE, creationflags=flags)
    try:
        for index in range(fps * seconds):
            process.stdin.write(frame(index / fps).tobytes())
        process.stdin.close()
        if process.wait():
            raise RuntimeError('Water loop encoder failed')
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    print('Rendered original 8-second silent water loop at 864 x 486, 20 fps.')


if __name__ == '__main__':
    main()
