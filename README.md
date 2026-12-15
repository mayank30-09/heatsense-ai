# HeatSense AI

HeatSense AI is a geospatial application for exploring urban heat observations, priority areas and intervention scenarios.

## Components

- FastAPI backend with raster, scene, heat-priority and intervention routes.
- React and TypeScript WebGIS client using Leaflet.
- GIS modules for Earth Engine inputs, spatial quality, heat-priority scoring and machine-learning workflows.
- SQLAlchemy and Alembic database components for PostGIS.

## Structure

~~~text
backend/     API and database integration
frontend/    WebGIS client
gis/         Geospatial and analysis modules
migrations/  Database migrations
tests/       Test code
scripts/     Analysis and validation utilities
~~~

## Setup

Use Python 3.12 and install the project dependencies in a virtual environment.

~~~sh
python -m venv .venv
python -m pip install -e ".[test]"
~~~

Copy .env.example to .env and configure a dedicated PostGIS database and local credentials. Configure authorized Earth Engine access for workflows that use it. Never commit the populated environment file.

Run the backend from the repository root after configuration.

~~~sh
python -m uvicorn backend.app.main:app --reload
~~~

Install and start the frontend in a second terminal.

~~~sh
cd frontend
npm ci
npm run dev
~~~

## Validation

~~~sh
python -m pytest
cd frontend
npm test
npm run build
~~~

Review test database configuration before running integration tests. Some workflows require external services and local datasets.

## Snapshot scope

This is a sanitized source snapshot. Historical commits, local environment files, datasets, model artifacts, internal audit logs and private reports are excluded. Development account examples and test fixtures use synthetic values. The original project history remains local.

Scientific outputs depend on data provenance and configuration. No model accuracy or live service result is claimed by this snapshot.
