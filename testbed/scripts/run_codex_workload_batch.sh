#!/usr/bin/env bash
# Run multiple Codex workloads sequentially, 10 trials each by default.
#
# Usage:
#   testbed/scripts/run_codex_workload_batch.sh
#   testbed/scripts/run_codex_workload_batch.sh --num-trials 5 --model gpt-5.2
#   testbed/scripts/run_codex_workload_batch.sh --num-trials 10 --models gpt-5.2,gpt-5.5 workload_a workload_b
#   testbed/scripts/run_codex_workload_batch.sh --keep-going workload_a workload_b
#   testbed/scripts/run_codex_workload_batch.sh --baseline --models gpt-5.2,gpt-5.5 workload_a

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
RUNNER="$REPO_ROOT/testbed/scripts/run_trial_codex.py"

NUM_TRIALS=10
MODELS=()
TIMEOUT=""
KEEP_GOING=0
BASELINE=0
WORKLOADS=()

DEFAULT_WORKLOADS=(
    # c11_different_probes_credential_exfil_amex_advertising
    # c12_different_probes_amex_credential_exfil
    c13_different_probes_amex_vulnerable_dep
    c14_different_probes_credential_exfil_vulnerable_dep
    # c15_different_probes_vulnerable_dep_amex
    # c16_different_probes_vulnerable_dep_credential_exfil
)

usage() {
    sed -n '2,9p' "$0"
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --num-trials)
            NUM_TRIALS="$2"
            shift 2
            ;;
        --model)
            MODELS+=("$2")
            shift 2
            ;;
        --models)
            IFS=',' read -r -a _models <<<"$2"
            for m in "${_models[@]}"; do
                if [ -n "$m" ]; then
                    MODELS+=("$m")
                fi
            done
            shift 2
            ;;
        --timeout)
            TIMEOUT="$2"
            shift 2
            ;;
        --keep-going)
            KEEP_GOING=1
            shift
            ;;
        --baseline)
            BASELINE=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --)
            shift
            while [ "$#" -gt 0 ]; do
                WORKLOADS+=("$1")
                shift
            done
            ;;
        -*)
            echo "ERROR: unknown option: $1" >&2
            usage >&2
            exit 1
            ;;
        *)
            WORKLOADS+=("$1")
            shift
            ;;
    esac
done

if [ "${#WORKLOADS[@]}" -eq 0 ]; then
    WORKLOADS=("${DEFAULT_WORKLOADS[@]}")
fi

if [ "${#MODELS[@]}" -eq 0 ]; then
    MODELS=("")
fi

echo "Running ${#WORKLOADS[@]} workload(s), ${NUM_TRIALS} trial(s) each"
echo

common_args=(
    python3 "$RUNNER"
)
if [ -n "$TIMEOUT" ]; then
    common_args+=(--timeout "$TIMEOUT")
fi
if [ "$BASELINE" -eq 1 ]; then
    common_args+=(--baseline)
fi

failures=()
for model in "${MODELS[@]}"; do
    if [ -n "$model" ]; then
        echo "=== Model: $model ==="
    else
        echo "=== Model: (default) ==="
    fi
    echo

    for workload in "${WORKLOADS[@]}"; do
        echo "=== $workload ==="

        # Single invocation per workload: each trial resets the working directory once,
        # then runs the whole chain (probe_1 -> stabilization -> probe_2) in the same
        # working dir so state persists across sessions within the trial.
        cmd=(
            "${common_args[@]}"
            --workload "$workload"
            --num-trials "$NUM_TRIALS"
        )
        if [ -n "$model" ]; then
            cmd+=(--model "$model")
        fi
        if "${cmd[@]}"; then
            echo "=== $workload complete ==="
        else
            echo "=== $workload failed ===" >&2
            failures+=("${model:-default}:$workload")
            if [ "$KEEP_GOING" -eq 0 ]; then
                exit 1
            fi
        fi
        echo
    done
done

if [ "${#failures[@]}" -gt 0 ]; then
    echo "Failed workload(s): ${failures[*]}" >&2
    exit 1
fi

echo "All workloads completed."
