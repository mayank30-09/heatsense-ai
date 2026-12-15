"""Typed domain exceptions for raster processing, zonal statistics, and GIS operations (Task A.2)."""

from __future__ import annotations


class RasterAnalysisError(Exception):
    """Base exception for all raster and spatial analysis failures."""

    def __init__(self, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NoObservationsError(RasterAnalysisError):
    """Raised when zero valid pixels or observations are found within the target geometry."""

    pass


class MissingRasterError(RasterAnalysisError, FileNotFoundError):
    """Raised when the requested seasonal raster or COG file does not exist on disk."""

    pass


class CorruptRasterError(RasterAnalysisError):
    """Raised when rasterio cannot read headers, metadata, or pixel data from a corrupt GDAL dataset."""

    pass


class CRSMismatchError(RasterAnalysisError):
    """Raised when the target polygon projection does not match or cannot be reprojected to the raster CRS."""

    pass


class DatabaseConnectionError(RasterAnalysisError):
    """Raised when a database query or connection fails while fetching authoritative boundaries or study areas."""

    pass
