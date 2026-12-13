from __future__ import annotations

import json
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from pydantic import BaseModel, ConfigDict, Field
from pyproj import Transformer
from rasterio.mask import mask
from rasterio.transform import from_origin
from shapely.geometry import Polygon, mapping


class MapOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    seed: int = Field(ge=0, le=2**64 - 1)
    width: int = Field(default=128, ge=16, le=1024)
    height: int = Field(default=128, ge=16, le=1024)


def project_wiesbaden() -> tuple[float, float]:
    return Transformer.from_crs("EPSG:4326", "EPSG:32632", always_xy=True).transform(8.2417, 50.0782)


def create_raster(path: Path, options: MapOptions) -> tuple[Polygon, tuple[float, float]]:
    x, y = project_wiesbaden()
    pixel_size = 100
    transform = from_origin(x - options.width * pixel_size / 2, y + options.height * pixel_size / 2, pixel_size, pixel_size)
    rows, columns = np.mgrid[: options.height, : options.width]
    rng = np.random.default_rng(options.seed)
    elevation = (180 + rows * 0.8 + columns * 0.35 + rng.normal(0, 3, (options.height, options.width))).astype("float32")
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=options.width,
        height=options.height,
        count=1,
        dtype=elevation.dtype,
        crs="EPSG:32632",
        transform=transform,
        nodata=-9999,
    ) as dataset:
        dataset.write(elevation, 1)
    left, top = rasterio.transform.xy(transform, 0, 0, offset="ul")
    right, bottom = rasterio.transform.xy(transform, options.height - 1, options.width - 1, offset="lr")
    polygon = Polygon([(left + 200, bottom + 200), (right - 200, bottom + 200), (right - 200, top - 200), (left + 200, top - 200)])
    if not polygon.is_valid or polygon.is_empty:
        raise ValueError("map polygon is invalid")
    with rasterio.open(path) as dataset:
        clipped, _ = mask(dataset, [mapping(polygon)], crop=True, filled=False)
        if clipped.count() == 0 or clipped.shape[1:] == elevation.shape:
            raise ValueError("map polygon does not overlap raster")
    return polygon, (x, y)


def create_map(output_dir: Path, options: MapOptions, calculation: dict[str, object]) -> dict[str, Path]:
    options = MapOptions.model_validate(options.model_dump())
    output_dir.mkdir(parents=True, exist_ok=True)
    raster_path = output_dir / "elevation.tif"
    image_path = output_dir / "elevation-map.png"
    metadata_path = output_dir / "metadata.json"
    polygon, (x, y) = create_raster(raster_path, options)
    with rasterio.open(raster_path) as dataset:
        elevation = dataset.read(1)
        figure, axis = plt.subplots(figsize=(8, 6), dpi=120)
        image = axis.imshow(elevation, extent=(dataset.bounds.left, dataset.bounds.right,
                                               dataset.bounds.bottom, dataset.bounds.top),
                            cmap="terrain", origin="upper")
        axis.contour(elevation, levels=8, colors="black", linewidths=0.35,
                     extent=(dataset.bounds.left, dataset.bounds.right,
                             dataset.bounds.bottom, dataset.bounds.top))
        px, py = polygon.exterior.xy
        axis.plot(px, py, color="crimson", linewidth=1.5, label="Simulation area")
        axis.set(title="Simulated elevation near Wiesbaden", xlabel="Easting (m, EPSG:32632)",
                 ylabel="Northing (m, EPSG:32632)")
        axis.legend(loc="upper right")
        figure.colorbar(image, ax=axis, label="Elevation (m)")
        figure.tight_layout()
        figure.savefig(image_path)
        plt.close(figure)
    metadata = {
        "simulation": "Synthetic elevation in metres; not a real terrain survey.",
        "seed": options.seed,
        "crs": "EPSG:32632",
        "projected_center": {"easting": x, "northing": y},
        "worker": calculation,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n")
    return {"raster": raster_path, "image": image_path, "metadata": metadata_path}


def raster_probe() -> dict[str, object]:
    with tempfile.TemporaryDirectory() as directory:
        polygon, position = create_raster(Path(directory) / "probe.tif", MapOptions(seed=42))
        with rasterio.open(Path(directory) / "probe.tif") as dataset:
            data = dataset.read(1)
            return {
                "crs": dataset.crs.to_string(),
                "transform": tuple(dataset.transform)[:6],
                "min": float(data.min()),
                "max": float(data.max()),
                "mask_area": float(polygon.area),
                "projected_position": position,
            }
