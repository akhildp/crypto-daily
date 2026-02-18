"""Setup script for crypto_pipeline package."""

from setuptools import setup, find_packages

setup(
    name="crypto_pipeline",
    version="1.0.0",
    packages=find_packages(),
    install_requires=[
        "ccxt>=4.0.0",
        "pandas>=2.0.0",
        "numpy>=1.24.0",
        "sqlalchemy>=2.0.0",
        "psycopg2-binary>=2.9.0",
        "apscheduler>=3.10.0",
        "python-dotenv>=1.0.0",
    ],
    python_requires=">=3.10",
)
