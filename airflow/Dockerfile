# Start from the official Airflow image (same version as in docker-compose.yaml)
FROM apache/airflow:3.4.0

# The project's own Python environment, separate from Airflow's,
# so their library versions never conflict.
COPY requirements.txt /tmp/requirements.txt

USER root
RUN mkdir /opt/pdp-venv && chown airflow /opt/pdp-venv
USER airflow

RUN python -m venv /opt/pdp-venv \
 && /opt/pdp-venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

# The repo is bind-mounted from Windows and shows up owned by another user, so git
# refuses it ("dubious ownership"). Trust this one path, for the airflow user.
RUN git config --global --add safe.directory /opt/pdp
