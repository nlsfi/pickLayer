#  Copyright (C) 2026 Abel Koszeghy
#
#
#  This file is part of PickLayer.
#
#  PickLayer is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  PickLayer is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with PickLayer. If not, see <https://www.gnu.org/licenses/>.

from pathlib import Path

import pytest
from qgis.core import (
    QgsFeature,
    QgsGeometry,
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
    QgsVectorLayerUtils,
)
from qgis.gui import QgsHighlight, QgsMapToolIdentify
from qgis.PyQt.QtCore import QPoint
from qgis.PyQt.QtWidgets import QMenu

from pickLayer.core import identifygeometry
from pickLayer.core.identifygeometry import IdentifyGeometry

RASTER_PATH = (
    Path(__file__).parent.parent / "data" / "raster" / "simple_raster_layer.tif"
)


@pytest.fixture
def map_tool(qgis_iface, qgis_new_project):
    return IdentifyGeometry(qgis_iface.mapCanvas())


@pytest.fixture
def vector_result():
    layer = QgsVectorLayer("Polygon?crs=EPSG:3067", "polygon_layer", "memory")
    feature = QgsVectorLayerUtils.createFeature(
        layer, QgsGeometry.fromWkt("Polygon ((0 0, 0 1, 1 1, 1 0, 0 0))")
    )
    layer.dataProvider().addFeatures([feature])
    QgsProject.instance().addMapLayer(layer)
    return QgsMapToolIdentify.IdentifyResult(layer, feature, {})


@pytest.fixture
def raster_result():
    layer = QgsRasterLayer(str(RASTER_PATH), "raster_layer")
    assert layer.isValid()
    QgsProject.instance().addMapLayer(layer)
    return QgsMapToolIdentify.IdentifyResult(layer, QgsFeature(), {})


def _canvas_highlights(map_tool):
    return [
        item
        for item in map_tool.canvas.scene().items()
        if isinstance(item, QgsHighlight)
    ]


@pytest.mark.parametrize("result_fixture", ["vector_result", "raster_result"])
def test_highlight_and_clear(map_tool, result_fixture, request):
    result = request.getfixturevalue(result_fixture)

    map_tool._highlight([result])

    assert len(map_tool._highlights) == 1
    assert len(_canvas_highlights(map_tool)) == 1

    map_tool._clear_highlights()

    assert map_tool._highlights == []
    assert _canvas_highlights(map_tool) == []


def test_choose_result_single_layer_skips_menu(map_tool, raster_result, mocker):
    m_menu = mocker.patch.object(identifygeometry, "QMenu")

    chosen = map_tool._choose_result([raster_result], QPoint(0, 0))

    assert chosen is raster_result
    m_menu.assert_not_called()


def test_choose_result_no_results(map_tool):
    assert map_tool._choose_result([], QPoint(0, 0)) is None


def test_choose_result_menu_highlights_on_hover(
    map_tool, vector_result, raster_result, monkeypatch
):
    highlight_counts = []

    class FakeMenu(QMenu):
        """Hovers every entry, then picks the last one."""

        def exec(self, *args):
            for action in self.actions():
                action.hover()
                highlight_counts.append(len(map_tool._highlights))
            return self.actions()[-1]

    monkeypatch.setattr(identifygeometry, "QMenu", FakeMenu)

    chosen = map_tool._choose_result([vector_result, raster_result], QPoint(0, 0))

    assert chosen is raster_result
    # Both the vector feature and the raster extent were highlighted on hover
    assert highlight_counts == [1, 1]
    # Highlights are removed once the menu closes
    assert map_tool._highlights == []
    assert _canvas_highlights(map_tool) == []
