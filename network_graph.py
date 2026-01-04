"""
Network Traffic Graph Widget for YASB
Displays real-time network traffic as a line graph (Kali Linux style)
"""
import logging
import sys
import os
from collections import deque

import psutil
from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QPainter, QPainterPath, QColor
from PyQt6.QtWidgets import QFrame, QHBoxLayout

# yasbのモジュールをインポート
try:
    from core.widgets. base import BaseWidget
    from core. utils.utilities import add_shadow
except ImportError as e:
    logging.error(f"Failed to import yasb modules: {e}")
    # ダミークラスで回避
    from PyQt6.QtWidgets import QWidget as BaseWidget
    def add_shadow(widget, shadow_config):
        pass


class NetworkGraphFrame(QFrame):
    """Custom QFrame for drawing network traffic graph"""
    
    def __init__(self, parent, width:  int, height: int):
        super().__init__(parent)
        self.parent_widget = parent
        self.setFixedSize(width, height)
        self.setContentsMargins(0, 0, 0, 0)
        
        # Data storage
        self.download_history = deque([0.0] * width, maxlen=width)
        self.upload_history = deque([0.0] * width, maxlen=width)
        
    def add_data_point(self, download_speed:  float, upload_speed: float):
        """Add new data point and trigger repaint"""
        self. download_history.append(download_speed)
        self.upload_history. append(upload_speed)
        self.update()  # Trigger paintEvent
        
    def paintEvent(self, event):
        """Draw the network traffic graph"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        
        width = float(self.width())
        height = float(self.height())
        
        if width <= 0 or height <= 0:
            return
            
        # Get colors from config
        download_color = QColor(self. parent_widget._download_color)
        upload_color = QColor(self.parent_widget._upload_color)
        
        # Calculate maximum value for scaling
        all_values = list(self.download_history) + list(self.upload_history)
        max_value = max(all_values) if any(all_values) else 1.0
        
        # Apply scale factor to prevent graph from being too flat
        if max_value < 1024:  # Less than 1 KB/s
            max_value = 1024
            
        # Draw download graph (filled area)
        if self.parent_widget._show_download:
            self._draw_graph(
                painter,
                self.download_history,
                download_color,
                width,
                height,
                max_value,
                filled=True
            )
        
        # Draw upload graph (filled area)
        if self.parent_widget._show_upload:
            self._draw_graph(
                painter,
                self.upload_history,
                upload_color,
                width,
                height,
                max_value,
                filled=True
            )
    
    def _draw_graph(self, painter, history, color, width, height, max_value, filled=False):
        """Draw a single graph line with optional fill"""
        if not history or len(history) < 2:
            return
            
        path = QPainterPath()
        step = width / len(history)
        
        # Start from bottom-left for filled graph
        if filled:
            path.moveTo(0, height)
        
        # Draw the line
        for i, value in enumerate(history):
            x = i * step
            # Normalize value to graph height (inverted:  0 at top, height at bottom)
            y = height - (value / max_value * height)
            y = max(0.0, min(height, y))  # Clamp to bounds
            
            if i == 0 and not filled:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        
        # Close path for filled graph
        if filled: 
            path.lineTo(width, height)
            path.closeSubpath()
            
            # Create semi-transparent fill
            fill_color = QColor(color)
            fill_color.setAlpha(80)  # 30% opacity
            painter.fillPath(path, fill_color)
            
            # Draw border line
            painter.setPen(color)
            # Redraw just the top line
            line_path = QPainterPath()
            for i, value in enumerate(history):
                x = i * step
                y = height - (value / max_value * height)
                y = max(0.0, min(height, y))
                if i == 0:
                    line_path.moveTo(x, y)
                else: 
                    line_path.lineTo(x, y)
            painter.drawPath(line_path)
        else:
            painter.setPen(color)
            painter.drawPath(path)


class NetworkGraphWidget(BaseWidget):
    """Network Traffic Graph Widget - displays upload/download as real-time graph"""
    
    # Minimal validation schema (yasbが期待する形式)
    validation_schema = {
        "update_interval": {"type": "integer", "default": 1000, "min": 100, "max": 10000},
        "graph_width": {"type": "integer", "default": 100, "min": 50, "max": 500},
        "graph_height": {"type": "integer", "default": 30, "min": 20, "max": 100},
        "download_color":  {"type": "string", "default": "#4A9EFF"},
        "upload_color": {"type": "string", "default":  "#FF6B6B"},
        "show_download": {"type": "boolean", "default": True},
        "show_upload":  {"type": "boolean", "default": True},
        "interface":  {"type": "string", "default": "auto"},
        "class_name": {"type": "string", "default": ""},
        "container_padding": {
            "type": "dict",
            "default": {"top": 0, "left":  0, "bottom": 0, "right": 0}
        },
        "container_shadow": {"type": "dict", "default":  None, "nullable": True},
    }
    
    def __init__(
        self,
        update_interval:  int = 1000,
        graph_width: int = 100,
        graph_height: int = 30,
        download_color:  str = "#4A9EFF",
        upload_color: str = "#FF6B6B",
        show_download: bool = True,
        show_upload:  bool = True,
        interface:  str = "auto",
        class_name: str = "",
        container_padding: dict = None,
        container_shadow: dict = None,
        **kwargs  # 追加の引数を無視
    ):
        super().__init__(class_name=f"network-graph-widget {class_name}")
        
        # Store configuration
        self._update_interval = update_interval
        self._graph_width = graph_width
        self._graph_height = graph_height
        self._download_color = download_color
        self._upload_color = upload_color
        self._show_download = show_download
        self._show_upload = show_upload
        self._interface = interface
        self._padding = container_padding or {"top": 0, "left":  0, "bottom": 0, "right": 0}
        self._container_shadow = container_shadow
        
        # Network tracking
        self._last_bytes_sent = 0
        self._last_bytes_recv = 0
        
        # Setup UI
        self._setup_ui()
        
        # Setup update timer
        self._timer = QTimer(self)
        self._timer.timeout. connect(self._update_network_data)
        self._timer. start(self._update_interval)
        
        # Initialize network counters
        self._initialize_network_counters()
        
        logging.info(f"NetworkGraphWidget initialized (interface: {self._interface})")
    
    def _setup_ui(self):
        """Setup the widget UI"""
        # Create container layout
        self._widget_container_layout = QHBoxLayout()
        self._widget_container_layout.setSpacing(0)
        self._widget_container_layout.setContentsMargins(
            self._padding. get("left", 0),
            self._padding.get("top", 0),
            self._padding.get("right", 0),
            self._padding.get("bottom", 0)
        )
        
        # Create container frame
        self._widget_container = QFrame()
        self._widget_container.setLayout(self._widget_container_layout)
        self._widget_container.setProperty("class", "widget-container")
        
        # Add shadow if configured
        if self._container_shadow: 
            try:
                add_shadow(self._widget_container, self._container_shadow)
            except: 
                pass  # Ignore if add_shadow is not available
        
        # Create graph frame
        self._graph_frame = NetworkGraphFrame(
            self,
            self._graph_width,
            self._graph_height
        )
        
        # Add graph to container
        self._widget_container_layout.addWidget(self._graph_frame)
        
        # Add container to main widget layout
        self.widget_layout.addWidget(self._widget_container)
    
    def _initialize_network_counters(self):
        """Initialize network byte counters"""
        try: 
            if self._interface.lower() == "auto":
                # Get default interface stats
                io_counters = psutil.net_io_counters()
                self._last_bytes_sent = io_counters.bytes_sent
                self._last_bytes_recv = io_counters.bytes_recv
            else:
                # Get specific interface stats
                io_counters = psutil.net_io_counters(pernic=True)
                if self._interface in io_counters:
                    self._last_bytes_sent = io_counters[self._interface].bytes_sent
                    self._last_bytes_recv = io_counters[self._interface].bytes_recv
                else:
                    logging.warning(f"Interface '{self._interface}' not found, falling back to 'auto'")
                    self._interface = "auto"
                    io_counters = psutil. net_io_counters()
                    self._last_bytes_sent = io_counters. bytes_sent
                    self._last_bytes_recv = io_counters.bytes_recv
        except Exception as e:
            logging.error(f"Failed to initialize network counters: {e}")
            self._last_bytes_sent = 0
            self._last_bytes_recv = 0
    
    def _update_network_data(self):
        """Update network traffic data and redraw graph"""
        try:
            # Get current network stats
            if self._interface.lower() == "auto":
                io_counters = psutil.net_io_counters()
                bytes_sent = io_counters.bytes_sent
                bytes_recv = io_counters.bytes_recv
            else:
                io_counters = psutil.net_io_counters(pernic=True)
                if self._interface in io_counters:
                    bytes_sent = io_counters[self._interface].bytes_sent
                    bytes_recv = io_counters[self._interface].bytes_recv
                else:
                    bytes_sent = 0
                    bytes_recv = 0
            
            # Calculate speed (bytes per second)
            interval_seconds = self._update_interval / 1000.0
            
            upload_speed = (bytes_sent - self._last_bytes_sent) / interval_seconds
            download_speed = (bytes_recv - self._last_bytes_recv) / interval_seconds
            
            # Update counters
            self._last_bytes_sent = bytes_sent
            self._last_bytes_recv = bytes_recv
            
            # Add data point to graph
            self._graph_frame.add_data_point(download_speed, upload_speed)
            
        except Exception as e: 
            logging.error(f"Failed to update network data: {e}")
