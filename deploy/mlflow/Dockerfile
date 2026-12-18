# MLflow tracking server image for game_cat.
# The same image runs locally (ml/compose.yaml) and on Cloud Run, so the MLflow
# version is set here and nowhere else on the server side. Keep it equal to the
# client pin in ml/pyproject.toml.
# No project IDs, bucket names, service URLs or secrets belong in this file:
# storage locations and credentials are passed at run time.
FROM ghcr.io/mlflow/mlflow:v3.18.2

# psycopg2-binary: Cloud SQL (PostgreSQL) backend store.
# google-cloud-storage: GCS as --artifacts-destination (the server proxies artifacts).
RUN pip install --no-cache-dir psycopg2-binary==2.9.13 google-cloud-storage==3.18.2

EXPOSE 5000
