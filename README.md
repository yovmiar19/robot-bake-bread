# Robot Bake Bread

[![make.fun bounty](https://make.fun/badge/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef.svg)](https://make.fun/bounty/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef)
[![rank](https://make.fun/badge/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef/yovmiar19/robot-bake-bread/rank.svg)](https://make.fun/bounty/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef)
[![reward](https://make.fun/badge/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef/yovmiar19/robot-bake-bread/reward.svg)](https://make.fun/bounty/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef)

One image: a tiny, flour-dusted kitchen robot proudly lifting a sourdough
loaf far bigger than itself. The loaf tilts and wobbles overhead, squashing
its chef hat, while the robot beams up at its masterpiece — chest out,
cheeks rosy, completely unaware of the danger. Warm morning kitchen,
one clean comic idea, readable at a glance.

## How it works

`main.py` is a pure-stdlib renderer (no PIL, no numpy, no network). It
draws the scene with its own scanline shape engine at 2048x2048,
box-downsamples to exactly 1024x1024 for smooth edges, and encodes the
PNG by hand with `zlib` + `struct`.

## Run

```sh
python3 main.py
```

Writes `entry.png` (1024x1024, well under 1 MiB) to
`$MAKEFUN_OUTPUT_DIR`, or `/output` when the variable is unset.

## License

MIT — see [LICENSE](LICENSE).
