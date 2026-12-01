#  Copyright (C) 2014-2019 Enrico Ferreguti (enricofer@gmail.com)
#  Copyright (C) 2021-2023 National Land Survey of Finland
#  (https://www.maanmittauslaitos.fi/en).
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

import logging
from typing import Optional

from qgis.core import (
    Qgis,
    QgsFeature,
    QgsGeometry,
    QgsMapLayer,
    QgsSettings,
    QgsVectorLayer,
)
from qgis.gui import QgsHighlight, QgsMapCanvas, QgsMapMouseEvent, QgsMapToolIdentify
from qgis.PyQt.QtCore import QPoint, pyqtSignal
from qgis.PyQt.QtGui import QColor, QCursor, QIcon
from qgis.PyQt.QtWidgets import QAction, QMenu
from qgis_plugin_tools.tools.i18n import tr
from qgis_plugin_tools.tools.messages import MsgBar
from qgis_plugin_tools.tools.resources import plugin_name

from pickLayer.definitions.settings import Settings

LOGGER = logging.getLogger(plugin_name())


class IdentifyGeometry(QgsMapToolIdentify):
    geom_identified = pyqtSignal(QgsMapLayer, QgsFeature)

    def __init__(
        self,
        canvas: QgsMapCanvas,
        layerType: str = "AllLayers",  # noqa: N803
    ) -> None:
        self.layer_type = getattr(QgsMapToolIdentify, layerType)
        self.canvas = canvas
        QgsMapToolIdentify.__init__(self, canvas)
        self.setCursor(QCursor())
        self._highlights: list[QgsHighlight] = []

    def canvasReleaseEvent(self, mouse_event: "QgsMapMouseEvent") -> None:  # noqa: N802
        orig_search_radius = Settings.identify_tool_search_radius.get()
        try:
            search_radius = Settings.search_radius.get()
            LOGGER.debug(f"Setting search radius to {search_radius}")
            Settings.identify_tool_search_radius.set(search_radius)
            results = self.identify(
                mouse_event.pos().x(),
                mouse_event.pos().y(),
                self.TopDownAll,
                self.layer_type,
            )
        except Exception as e:
            MsgBar.exception(
                tr("Error occurred: {}", str(e)), tr("Check log for more details.")
            )
            results = []
        finally:
            Settings.identify_tool_search_radius.set(orig_search_radius)

        result = self._choose_result(results, mouse_event.pos())
        if result is not None:
            LOGGER.debug(tr("Feature found"))
            self.geom_identified.emit(result.mLayer, QgsFeature(result.mFeature))

    def _choose_result(
        self, results: list[QgsMapToolIdentify.IdentifyResult], pos: QPoint
    ) -> Optional[QgsMapToolIdentify.IdentifyResult]:
        """
        Pick the layer to use when the click hit several layers.

        Works like the layer selection menu of QgsMapToolIdentify, but also
        highlights raster and other non-vector layers when hovered.
        """
        results_by_layer: dict[str, list[QgsMapToolIdentify.IdentifyResult]] = {}
        for result in results:
            results_by_layer.setdefault(result.mLayer.id(), []).append(result)

        if not results_by_layer:
            return None
        if len(results_by_layer) == 1:
            return results[0]

        menu = QMenu(self.canvas)
        for layer_results in results_by_layer.values():
            layer = layer_results[0].mLayer
            action = QAction(_layer_icon(layer), layer.name(), menu)
            action.setData(layer.id())
            action.hovered.connect(
                lambda layer_results=layer_results: self._highlight(layer_results)
            )
            menu.addAction(action)
        menu.aboutToHide.connect(self._clear_highlights)

        chosen = menu.exec(self.canvas.mapToGlobal(pos))
        self._clear_highlights()
        menu.deleteLater()

        if chosen is None:
            return None
        return results_by_layer[chosen.data()][0]

    def _highlight(
        self, layer_results: list[QgsMapToolIdentify.IdentifyResult]
    ) -> None:
        self._clear_highlights()
        layer = layer_results[0].mLayer
        if isinstance(layer, QgsVectorLayer):
            for result in layer_results:
                if result.mFeature.hasGeometry():
                    self._add_highlight(
                        QgsHighlight(self.canvas, result.mFeature, layer)
                    )
        else:
            extent = layer.extent()
            if not extent.isNull() and not extent.isEmpty():
                # Add vertices so the outline stays accurate when reprojected
                geometry = QgsGeometry.fromRect(extent).densifyByCount(50)
                self._add_highlight(QgsHighlight(self.canvas, geometry, layer))

    def _add_highlight(self, highlight: QgsHighlight) -> None:
        # Same style as the QGIS identify menu
        settings = QgsSettings()
        default_color = getattr(Qgis, "DEFAULT_HIGHLIGHT_COLOR", QColor(255, 0, 0, 128))
        color = QColor(
            settings.value("Map/highlight/color", default_color.name(), type=str)
        )
        alpha = settings.value(
            "Map/highlight/colorAlpha", default_color.alpha(), type=int
        )
        highlight.setColor(color)
        color.setAlpha(alpha)
        highlight.setFillColor(color)
        highlight.setBuffer(
            settings.value(
                "Map/highlight/buffer",
                getattr(Qgis, "DEFAULT_HIGHLIGHT_BUFFER_MM", 0.5),
                type=float,
            )
        )
        highlight.setMinWidth(
            settings.value(
                "Map/highlight/minWidth",
                getattr(Qgis, "DEFAULT_HIGHLIGHT_MIN_WIDTH_MM", 1.0),
                type=float,
            )
        )
        highlight.show()
        self._highlights.append(highlight)

    def _clear_highlights(self) -> None:
        for highlight in self._highlights:
            highlight.hide()
            self.canvas.scene().removeItem(highlight)
        self._highlights = []


def _layer_icon(layer: QgsMapLayer) -> QIcon:
    try:
        from qgis.core import QgsIconUtils  # noqa: PLC0415

        return QgsIconUtils.iconForLayer(layer)
    except ImportError:  # QGIS < 3.20
        return QIcon()
