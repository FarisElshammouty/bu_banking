#!/usr/bin/env bash
# ChaseGuard mutation testing runner.
#
# Usage:
#   ./run_mutation_tests.sh              # Run mutmut on the configured paths
#   ./run_mutation_tests.sh results      # Show the last run's results
#   ./run_mutation_tests.sh show <id>    # Show a specific surviving mutant
#   ./run_mutation_tests.sh html         # Generate the HTML report in html/
set -euo pipefail

# Make sure test deps are installed
if ! python -c "import mutmut" 2>/dev/null; then
  echo "Installing mutation-testing dependencies..."
  pip install -r requirements-mutation.txt
fi

CMD="${1:-run}"

case "$CMD" in
  run)
    echo "[mutmut] Running mutation tests — this may take a while."
    python -m mutmut run --no-progress
    echo
    echo "[mutmut] Done. Run './run_mutation_tests.sh results' to see what survived."
    ;;
  results)
    python -m mutmut results
    ;;
  show)
    if [ $# -lt 2 ]; then
      echo "Usage: $0 show <mutant-id>"
      exit 1
    fi
    python -m mutmut show "$2"
    ;;
  html)
    python -m mutmut html
    echo "[mutmut] HTML report written to html/"
    ;;
  clean)
    rm -rf .mutmut-cache html/
    echo "[mutmut] Cleaned cache."
    ;;
  *)
    echo "Unknown command: $CMD"
    echo "Usage: $0 [run|results|show <id>|html|clean]"
    exit 1
    ;;
esac
