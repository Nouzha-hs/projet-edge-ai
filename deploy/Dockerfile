FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir paho-mqtt>=2.1.0 numpy>=1.24.0

COPY data/parcels_soil_profiles.json /app/data/parcels_soil_profiles.json
COPY firmware_stm32/simulator/tinyml_runtime.py /app/firmware_stm32/simulator/tinyml_runtime.py
COPY firmware_stm32/Drivers_Custom/Inc/tinyml_model_souss.json /app/firmware_stm32/Drivers_Custom/Inc/tinyml_model_souss.json
COPY fog_server/fog_coordinator.py /app/fog_server/fog_coordinator.py
COPY fog_server/edge_parcel_node.py /app/fog_server/edge_parcel_node.py
COPY cloud_server/cloud_service.py /app/cloud_server/cloud_service.py

ENV PYTHONUNBUFFERED=1
