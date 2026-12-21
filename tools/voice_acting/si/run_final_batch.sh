#!/usr/bin/env bash
# Run from any directory. Use --dry-run for the pending list.
set -euo pipefail
cd "$(dirname "$0")/../../.."
si_usecode="${SI_USECODE:-$HOME/games/U7-dual/Ultima_7_SI/patch/usecode.zh}"
si_output="${SI_OUTPUT:-voice/si/all_npcs_cuda}"
si_python="${SI_PYTHON:-.venv/bin/python}"
si_tools=tools/voice_acting/si
si_logs=()
for si_log in voice/si/voice_acting_log.csv "$(dirname "$si_usecode")/voice_acting/voice_acting_log.csv"; do
    if [[ -f "$si_log" ]]; then
        si_logs+=(--log "$si_log")
    fi
done
"$si_python" -u "$si_tools/generate_all_npc_voices.py" \
    --usecode "$si_usecode" --backend cuda --output "$si_output" \
    --merge-existing --final-batch --skip-unassigned "$@"
for si_arg in "$@"; do
    case "$si_arg" in
        --dry-run|--help|-h) exit 0 ;;
    esac
done
"$si_python" "$si_tools/audit_si_voices.py" --final-batch \
    --usecode "$si_usecode" --output "$si_output" "${si_logs[@]}" \
    --report "$si_output/../coverage.csv"
