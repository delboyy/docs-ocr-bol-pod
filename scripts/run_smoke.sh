#!/bin/bash
set -e
echo "Running smoke test..."
source venv/bin/activate
pytest tests/integration/test_smoke.py -v -s
echo "Smoke test complete!"
