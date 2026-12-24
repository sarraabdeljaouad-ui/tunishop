# Airflow, plus les pilotes SQL Server et PostgreSQL
FROM apache/airflow:3.3.2
COPY requirements.txt /requirements.txt
# la version d'Airflow est répétée : pip ne peut pas la changer
RUN pip install --no-cache-dir "apache-airflow==${AIRFLOW_VERSION}" -r /requirements.txt
