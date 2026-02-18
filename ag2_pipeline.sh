#!/bin/bash

# Source environment variables from .env
if [ -f ".env" ]; then
    set -a
    source .env
    set +a
elif [ -f "postmorty/.env" ]; then
    set -a
    source postmorty/.env
    set +a
else
    echo "Warning: .env not found, using existing environment variables."
fi

# Override DB_HOST if it's set to 'db' (docker service name) but we're running locally
if [ "$DB_HOST" = "db" ]; then
    echo "Notice: Overriding DB_HOST 'db' with 'localhost' for local execution"
    export DB_HOST=localhost
fi

# Ensure PYTHONPATH includes AG2/
export PYTHONPATH=$PYTHONPATH:$(pwd)/AG2

# Use virtual environment python if available
if [ -f "postmorty/.venv/bin/python" ]; then
    PYTHON="postmorty/.venv/bin/python"
elif [ -f ".venv/bin/python" ]; then
    PYTHON=".venv/bin/python"
else
    PYTHON="python3"
fi

# Run the pipeline script
exec $PYTHON AG2/scripts/run_pipeline.py "$@"
