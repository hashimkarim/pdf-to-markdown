#!/bin/bash
# Same OCR pipeline, two implementations: Python indra-ocr 1.1.2 vs the Rust port in
# oar-ocr 0.12.0 (which reproduces indra-ocr 1.1.2 with the v1.1.0 models). CPU only,
# 200 dpi, OCR mode (both ignore the text layer). Both are pinned to the same CPU cores
# with taskset and may use all of them: Rust through ONNX Runtime threads with one page
# worker, Python through its --cores page parallelism. Runs
# alternate N times per file; min and median are reported (the machine is shared).
#   BENCH_DIR=... bench/rust/indra_python_vs_rust.sh <oar-binary> <runs> <cpu-list> <pdf>...
# Models: hf download datalab-to/indra-ocr --revision v1.1.0 --local-dir $BENCH_DIR/rust/indra-v1.1.0
set -euo pipefail
OAR=$1; RUNS=$2; CPUS=$3; shift 3
NCPU=$(taskset -c "$CPUS" nproc)
MODELS=$BENCH_DIR/rust/indra-v1.1.0
OUT=$BENCH_DIR/runs/indra-impl-cpus$CPUS
mkdir -p "$OUT"; rm -f "$OUT/times.txt"
export CUDA_VISIBLE_DEVICES=
PY=(uv run --no-project --python 3.12 --with indra-ocr==1.1.2)
"${PY[@]}" python -c "import indra_ocr"  # warm the uv environment
for pdf in "$@"; do
  name=$(basename "$pdf" .pdf)
  for run in $(seq "$RUNS"); do
    rm -rf "$OUT/rust-$name" "$OUT/python-$name"; mkdir -p "$OUT/rust-$name" "$OUT/python-$name"
    /usr/bin/time -o "$OUT/t" -f "%e %M %U %S" taskset -c "$CPUS" "$OAR" indra "$pdf" --device cpu --workers 1 --dpi 200 \
      --model-dir "$MODELS" -o "$OUT/rust-$name" > /dev/null 2>&1
    echo "rust $name $(cat "$OUT/t")" >> "$OUT/times.txt"
    /usr/bin/time -o "$OUT/t" -f "%e %M %U %S" taskset -c "$CPUS" "${PY[@]}" indra-ocr "$pdf" --mode ocr --cores "$NCPU" --dpi 200 \
      --model-dir "$MODELS" --out "$OUT/python-$name" > /dev/null 2>&1
    echo "python $name $(cat "$OUT/t")" >> "$OUT/times.txt"
  done
done
python3 - "$OUT/times.txt" "$CPUS" <<'PY'
import sys, statistics, collections
rows = collections.defaultdict(list)
for line in open(sys.argv[1]):
    impl, name, wall, rss, user, system = line.split()
    rows[(name, impl)].append((float(wall), int(rss), float(user) + float(system)))
for (name, impl), values in sorted(rows.items()):
    walls = [v[0] for v in values]
    best = min(values)
    print(f"cpus={sys.argv[2]} {name:24s} {impl:6s} runs={len(walls)} min={best[0]:.2f}s median={statistics.median(walls):.2f}s "
          f"cpu_time_at_min={best[2]:.2f}s peak_rss={max(v[1] for v in values) / 1024:.0f}MB")
PY
