# AG2 Crypto Pipeline Deployment Guide

This guide describes how to deploy the AG2 crypto pipeline on a Linux VPS.

## Prerequisites

- **OS**: Linux (Ubuntu 20.04+ recommended)
- **Python**: Version 3.10 or higher
- **Database**: PostgreSQL
- **Git**: For cloning the repository

## Installation

1.  **Clone the repository** (if not already on the VPS):
    ```bash
    git clone https://github.com/yourusername/crypto-daily.git
    cd crypto-daily
    ```

2.  **Set up a Virtual Environment**:
    It is recommended to use a virtual environment to manage dependencies.
    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    ```

3.  **Install Dependencies**:
    Install the required Python packages from the `AG2` directory.
    ```bash
    pip install -r AG2/requirements.txt
    ```

## Configuration

The pipeline expects environment variables to be set. The `ag2_pipeline.sh` script looks for a `.env` file in the project root.

1.  **Create the configuration file**:
    ```bash
    nano .env
    ```

2.  **Add the following configuration** (adjust values for your PostgreSQL setup):
    ```env
    # Database Configuration
    DB_HOST=localhost
    DB_PORT=5432
    DB_NAME=crypto_data
    DB_USER=your_db_user
    DB_PASSWORD=your_db_password

    # Logging (Optional)
    LOG_LEVEL=INFO
    LOG_FILE=crypto_pipeline.log
    ```

## Database Initialization

Before running the pipeline for the first time, you must create the necessary database tables.

1.  **Run the initialization script**:
    Make sure your virtual environment is active (`source .venv/bin/activate`).
    
    ```bash
    # Set PYTHONPATH to include AG2 and run the init script
    export PYTHONPATH=$PYTHONPATH:$(pwd)/AG2
    python AG2/scripts/init_database.py
    ```

    You should see output confirming that tables have been created.

## Manual Run (Testing)

You can manually trigger the pipeline to ensure everything is working correctly.

```bash
./ag2_pipeline.sh --verbose
```

## Automation (Cron Job)

To run the pipeline automatically every 4 hours, set up a cron job.

1.  **Open the crontab editor**:
    ```bash
    crontab -e
    ```

2.  **Add the cron schedule**:
    Replace `/path/to/crypto-daily` with the absolute path to your project directory.
    
    ```cron
    # Run AG2 pipeline every 4 hours
    0 */4 * * * /path/to/crypto-daily/ag2_pipeline.sh >> /path/to/crypto-daily/cron.log 2>&1
    ```

3.  **Permissions**:
    Ensure the script is executable:
    ```bash
    chmod +x /path/to/crypto-daily/ag2_pipeline.sh
    ```

## Troubleshooting

- **Database Connection Errors**: Check `postmorty/.env` credentials and ensure PostgreSQL calls are allowed from `localhost`.
- **Missing Module Errors**: Ensure you are running commands from the root `crypto-daily` directory and that `PYTHONPATH` is set correctly (the `ag2_pipeline.sh` script handles this for the cron job).
