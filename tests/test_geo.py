import tempfile
import unittest
import json
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.mask import mask
from shapely.geometry import box, mapping

from portable_geo_spike.geo import MapOptions, create_map, create_raster, project_wiesbaden


class GeoTests(unittest.TestCase):
    def test_projected_raster_and_partial_polygon_mask(self):
        x, y = project_wiesbaden()
        self.assertAlmostEqual(x, 445_000, delta=5_000)
        self.assertAlmostEqual(y, 5_545_000, delta=5_000)
        lon, lat = Transformer.from_crs("EPSG:32632", "EPSG:4326", always_xy=True).transform(x, y)
        self.assertLess(abs(lon - 8.2417), 1e-6)
        self.assertLess(abs(lat - 50.0782), 1e-6)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "elevation.tif"
            create_raster(path, MapOptions(seed=42))
            with rasterio.open(path) as dataset:
                elevation = dataset.read(1)
                self.assertEqual(dataset.crs.to_string(), "EPSG:32632")
                self.assertEqual(dataset.transform.a, 100)
                self.assertEqual(dataset.transform.e, -100)
                self.assertGreater(float(np.ptp(elevation)), 1)
                self.assertEqual((dataset.width, dataset.height), (128, 128))
                clipped, _ = mask(
                    dataset,
                    [mapping(box(dataset.bounds.left + 200, dataset.bounds.bottom + 200,
                                 dataset.bounds.right - 200, dataset.bounds.top - 200))],
                    crop=True,
                    filled=False,
                )
                self.assertGreater(clipped.count(), 0)
                self.assertLess(clipped.shape[1] * clipped.shape[2], dataset.width * dataset.height)
            self.assertTrue(path.is_file())

    def test_map_outputs_raster_png_and_worker_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            outputs = create_map(Path(directory), MapOptions(seed=42), {"estimate": 3.14})
            self.assertEqual(set(outputs), {"raster", "image", "metadata"})
            with rasterio.open(outputs["raster"]) as dataset:
                self.assertEqual((dataset.width, dataset.height), (128, 128))
                self.assertEqual(dataset.crs.to_string(), "EPSG:32632")
            import matplotlib.image as mpimg

            pixels = mpimg.imread(outputs["image"])
            self.assertEqual(pixels.shape[:2], (720, 960))
            self.assertGreater(float(np.ptp(pixels)), 0.1)
            metadata = json.loads(outputs["metadata"].read_text())
            self.assertEqual(metadata["worker"], {"estimate": 3.14})
            self.assertIn("not a real terrain survey", metadata["simulation"])

    def test_invalid_options_fail_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "output"
            with self.assertRaises(ValueError):
                MapOptions(seed=42, width=8)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
