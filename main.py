#!/usr/bin/env python3
"""
SVG Polygon to GRBL Laser G-code Converter
Implements contour-aligned masked raster engraving strategy with continuous scanlines
"""

import xml.etree.ElementTree as ET
import re
import math
from typing import List, Tuple, Optional
from dataclasses import dataclass
import sys


@dataclass
class Point:
    """2D point representation"""
    x: float
    y: float
    
    def __sub__(self, other):
        return Point(self.x - other.x, self.y - other.y)
    
    def distance_to(self, other):
        dx = self.x - other.x
        dy = self.y - other.y
        return math.sqrt(dx*dx + dy*dy)


@dataclass
class Polygon:
    """Polygon with vertices"""
    points: List[Point]
    is_hole: bool = False
    
    def bounds(self):
        """Get bounding box"""
        xs = [p.x for p in self.points]
        ys = [p.y for p in self.points]
        return min(xs), min(ys), max(xs), max(ys)
    
    def centroid(self):
        """Calculate polygon centroid"""
        x_sum = sum(p.x for p in self.points)
        y_sum = sum(p.y for p in self.points)
        n = len(self.points)
        return Point(x_sum / n, y_sum / n)
    
    def is_point_inside(self, point: Point) -> bool:
        """Ray casting algorithm for point-in-polygon test"""
        x, y = point.x, point.y
        n = len(self.points)
        inside = False
        
        p1 = self.points[0]
        for i in range(1, n + 1):
            p2 = self.points[i % n]
            if y > min(p1.y, p2.y):
                if y <= max(p1.y, p2.y):
                    if x <= max(p1.x, p2.x):
                        if p1.y != p2.y:
                            xinters = (y - p1.y) * (p2.x - p1.x) / (p2.y - p1.y) + p1.x
                        if p1.x == p2.x or x <= xinters:
                            inside = not inside
            p1 = p2
        
        return inside
    
    def signed_area(self):
        """Calculate signed area (positive for CCW, negative for CW)"""
        area = 0.0
        n = len(self.points)
        for i in range(n):
            j = (i + 1) % n
            area += self.points[i].x * self.points[j].y
            area -= self.points[j].x * self.points[i].y
        return area / 2.0


class SVGParser:
    """Parse SVG file and extract polygons"""
    
    @staticmethod
    def parse_points(points_str: str) -> List[Point]:
        """Parse SVG polygon points attribute"""
        # Clean and split the points string
        points_str = re.sub(r'[,\s]+', ' ', points_str.strip())
        coords = list(map(float, points_str.split()))
        
        points = []
        for i in range(0, len(coords), 2):
            points.append(Point(coords[i], coords[i+1]))
        
        return points
    
    @staticmethod
    def get_bounding_box(polygons: List[Polygon]):
        """Get bounding box of all polygons"""
        if not polygons:
            return 0, 0, 0, 0
        
        all_bounds = [p.bounds() for p in polygons]
        min_x = min(b[0] for b in all_bounds)
        min_y = min(b[1] for b in all_bounds)
        max_x = max(b[2] for b in all_bounds)
        max_y = max(b[3] for b in all_bounds)
        
        return min_x, min_y, max_x, max_y
    
    @staticmethod
    def scale_polygons(polygons: List[Polygon], scale: float) -> List[Polygon]:
        """
        Scale all polygons by a factor around their center
        
        Args:
            polygons: List of polygons to scale
            scale: Scale factor (2.0 = 2x bigger, 0.5 = 2x smaller)
        
        Returns:
            Scaled polygons
        """
        if scale == 1.0:
            return polygons
        
        # Get bounding box center
        min_x, min_y, max_x, max_y = SVGParser.get_bounding_box(polygons)
        center_x = (min_x + max_x) / 2
        center_y = (min_y + max_y) / 2
        
        # Scale around center
        scaled_polygons = []
        for polygon in polygons:
            scaled_points = []
            for p in polygon.points:
                # Translate to origin, scale, translate back
                new_x = (p.x - center_x) * scale + center_x
                new_y = (p.y - center_y) * scale + center_y
                scaled_points.append(Point(new_x, new_y))
            
            scaled_poly = Polygon(scaled_points)
            scaled_poly.is_hole = polygon.is_hole
            scaled_polygons.append(scaled_poly)
        
        return scaled_polygons
    
    @staticmethod
    def center_in_dimensions(polygons: List[Polygon], workspace_width: float = None, 
                            workspace_height: float = None) -> List[Polygon]:
        """
        Center polygons within workspace dimensions without scaling
        
        Args:
            polygons: List of polygons to center
            workspace_width: Workspace width in mm (None = no centering in X)
            workspace_height: Workspace height in mm (None = no centering in Y)
        
        Returns:
            Centered polygons at original size
        """
        if not workspace_width and not workspace_height:
            return polygons
        
        # Get current bounding box
        min_x, min_y, max_x, max_y = SVGParser.get_bounding_box(polygons)
        current_width = max_x - min_x
        current_height = max_y - min_y
        
        # Calculate centering offsets
        offset_x = 0
        offset_y = 0
        
        if workspace_width:
            offset_x = (workspace_width - current_width) / 2 - min_x
        
        if workspace_height:
            offset_y = (workspace_height - current_height) / 2 - min_y
        
        # Apply offset to center
        centered_polygons = []
        for polygon in polygons:
            centered_points = [Point(p.x + offset_x, p.y + offset_y) for p in polygon.points]
            centered_poly = Polygon(centered_points)
            centered_poly.is_hole = polygon.is_hole
            centered_polygons.append(centered_poly)
        
        return centered_polygons
    
    @staticmethod
    def parse_svg(filename: str) -> List[Polygon]:
        """Parse SVG file and return list of polygons"""
        try:
            tree = ET.parse(filename)
            root = tree.getroot()
        except Exception as e:
            print(f"Error parsing SVG: {e}")
            sys.exit(1)
        
        # Handle namespace
        ns = {'svg': 'http://www.w3.org/2000/svg'}
        
        polygons = []
        
        # Find all polygon elements
        for poly_elem in root.findall('.//svg:polygon', ns):
            points_str = poly_elem.get('points', '')
            if points_str:
                points = SVGParser.parse_points(points_str)
                if len(points) >= 3:
                    poly = Polygon(points)
                    polygons.append(poly)
        
        # Also check without namespace (for simpler SVG files)
        if not polygons:
            for poly_elem in root.findall('.//polygon'):
                points_str = poly_elem.get('points', '')
                if points_str:
                    points = SVGParser.parse_points(points_str)
                    if len(points) >= 3:
                        poly = Polygon(points)
                        polygons.append(poly)
        
        if not polygons:
            print("Warning: No polygons found in SVG")
            return polygons
        
        # Flip Y coordinates (SVG Y down, CNC Y up)
        polygons = SVGParser.flip_y_coordinates(polygons)
        
        return polygons
    
    @staticmethod
    def flip_y_coordinates(polygons: List[Polygon]) -> List[Polygon]:
        """Flip Y coordinates to convert from SVG (Y down) to CNC (Y up)"""
        if not polygons:
            return polygons
        
        # Get bounding box
        min_x, min_y, max_x, max_y = SVGParser.get_bounding_box(polygons)
        
        # Flip around horizontal center line
        center_y = (min_y + max_y) / 2
        
        flipped_polygons = []
        for polygon in polygons:
            flipped_points = []
            for p in polygon.points:
                # Flip Y: distance from center stays same but on opposite side
                new_y = 2 * center_y - p.y
                flipped_points.append(Point(p.x, new_y))
            
            flipped_poly = Polygon(flipped_points)
            flipped_poly.is_hole = polygon.is_hole
            flipped_polygons.append(flipped_poly)
        
        return flipped_polygons


class RasterEngine:
    """Generate raster scanlines for polygon engraving"""
    
    def __init__(self, line_spacing: float = 0.1):
        """
        Initialize raster engine
        
        Args:
            line_spacing: Distance between scanlines in mm
        """
        self.line_spacing = line_spacing
    
    def line_intersect_edge(self, y: float, p1: Point, p2: Point) -> Optional[float]:
        """
        Find x-coordinate where horizontal line at y intersects edge p1-p2
        
        Returns:
            x-coordinate of intersection or None if no intersection
        """
        # Check if line intersects edge's y-range
        if min(p1.y, p2.y) <= y <= max(p1.y, p2.y):
            # Avoid division by zero for horizontal edges
            if abs(p2.y - p1.y) < 1e-10:
                return None
            
            # Calculate x-coordinate of intersection
            t = (y - p1.y) / (p2.y - p1.y)
            x = p1.x + t * (p2.x - p1.x)
            return x
        
        return None
    
    def get_scanline_intersections(self, y: float, polygon: Polygon) -> List[float]:
        """
        Get all x-coordinates where scanline at y intersects polygon
        
        Returns:
            Sorted list of x-coordinates
        """
        intersections = []
        n = len(polygon.points)
        
        for i in range(n):
            p1 = polygon.points[i]
            p2 = polygon.points[(i + 1) % n]
            
            x = self.line_intersect_edge(y, p1, p2)
            if x is not None:
                intersections.append(x)
        
        # Remove duplicates and sort
        intersections = sorted(list(set(intersections)))
        
        return intersections
    
    def generate_scanlines(self, polygon: Polygon, holes: List[Polygon] = None):
        """
        Generate raster scanlines for a single polygon with optional holes
        
        Args:
            polygon: Main polygon to engrave
            holes: List of hole polygons to mask out
        
        Returns:
            List of scanlines, where each scanline is a list of (point, laser_on) tuples
            representing continuous motion with laser power modulation
        """
        if holes is None:
            holes = []
        
        min_x, min_y, max_x, max_y = polygon.bounds()
        
        scanlines = []
        y = min_y + self.line_spacing / 2
        direction = 1  # 1 for left-to-right, -1 for right-to-left
        
        while y <= max_y:
            # Get intersections with main polygon
            poly_xs = self.get_scanline_intersections(y, polygon)
            
            if len(poly_xs) >= 2:
                # Collect all solid intervals from this polygon
                all_solid_intervals = []
                for i in range(0, len(poly_xs) - 1, 2):
                    all_solid_intervals.append((poly_xs[i], poly_xs[i + 1]))
                
                # Collect all hole intervals at this Y
                all_hole_intervals = []
                for hole in holes:
                    hole_xs = self.get_scanline_intersections(y, hole)
                    if len(hole_xs) >= 2:
                        for j in range(0, len(hole_xs) - 1, 2):
                            all_hole_intervals.append((hole_xs[j], hole_xs[j + 1]))
                
                # Find leftmost and rightmost points
                all_xs = []
                for start, end in all_solid_intervals:
                    all_xs.extend([start, end])
                
                leftmost = min(all_xs)
                rightmost = max(all_xs)
                
                # Build path with laser modulation
                path = []
                
                if direction > 0:
                    # Left to right
                    current_x = leftmost
                    path.append((Point(current_x, y), False))
                    
                    # Create transition events
                    transitions = []
                    
                    for start, end in all_solid_intervals:
                        transitions.append((start, 'solid_start'))
                        transitions.append((end, 'solid_end'))
                    
                    for start, end in all_hole_intervals:
                        transitions.append((start, 'hole_start'))
                        transitions.append((end, 'hole_end'))
                    
                    transitions.sort(key=lambda t: t[0])
                    
                    solid_depth = 0
                    hole_depth = 0
                    
                    for x, event_type in transitions:
                        if x <= current_x:
                            if event_type == 'solid_start':
                                solid_depth += 1
                            elif event_type == 'solid_end':
                                solid_depth -= 1
                            elif event_type == 'hole_start':
                                hole_depth += 1
                            elif event_type == 'hole_end':
                                hole_depth -= 1
                            continue
                        
                        laser_on = solid_depth > 0 and hole_depth == 0
                        
                        if x > current_x:
                            path.append((Point(x, y), laser_on))
                            current_x = x
                        
                        if event_type == 'solid_start':
                            solid_depth += 1
                        elif event_type == 'solid_end':
                            solid_depth -= 1
                        elif event_type == 'hole_start':
                            hole_depth += 1
                        elif event_type == 'hole_end':
                            hole_depth -= 1
                    
                    if current_x < rightmost:
                        path.append((Point(rightmost, y), False))
                
                else:
                    # Right to left
                    current_x = rightmost
                    path.append((Point(current_x, y), False))
                    
                    transitions = []
                    
                    for start, end in all_solid_intervals:
                        transitions.append((start, 'solid_start'))
                        transitions.append((end, 'solid_end'))
                    
                    for start, end in all_hole_intervals:
                        transitions.append((start, 'hole_start'))
                        transitions.append((end, 'hole_end'))
                    
                    transitions.sort(key=lambda t: t[0], reverse=True)
                    
                    solid_depth = 0
                    hole_depth = 0
                    
                    for x, event_type in transitions:
                        if x >= current_x:
                            if event_type == 'solid_end':
                                solid_depth += 1
                            elif event_type == 'solid_start':
                                solid_depth -= 1
                            elif event_type == 'hole_end':
                                hole_depth += 1
                            elif event_type == 'hole_start':
                                hole_depth -= 1
                            continue
                        
                        laser_on = solid_depth > 0 and hole_depth == 0
                        
                        if x < current_x:
                            path.append((Point(x, y), laser_on))
                            current_x = x
                        
                        if event_type == 'solid_end':
                            solid_depth += 1
                        elif event_type == 'solid_start':
                            solid_depth -= 1
                        elif event_type == 'hole_end':
                            hole_depth += 1
                        elif event_type == 'hole_start':
                            hole_depth -= 1
                    
                    if current_x > leftmost:
                        path.append((Point(leftmost, y), False))
                
                if path:
                    scanlines.append(path)
                
                direction *= -1  # Alternate direction for efficiency
            
            y += self.line_spacing
        
        return scanlines
    
    def generate_scanlines_even_odd(self, polygons: List[Polygon]):
        """
        Generate raster scanlines for all polygons using even-odd fill rule
        
        Even-odd rule: laser on when inside even number of polygons (0, 2, 4...),
                       laser off when inside odd number of polygons (1, 3, 5...)
        
        Args:
            polygons: List of all polygons to process
        
        Returns:
            List of scanlines, where each scanline is a list of (point, laser_on) tuples
        """
        if not polygons:
            return []
        
        # Calculate global bounding box
        all_bounds = [p.bounds() for p in polygons]
        min_x = min(b[0] for b in all_bounds)
        min_y = min(b[1] for b in all_bounds)
        max_x = max(b[2] for b in all_bounds)
        max_y = max(b[3] for b in all_bounds)
        
        scanlines = []
        y = min_y + self.line_spacing / 2
        direction = 1  # 1 for left-to-right, -1 for right-to-left
        
        while y <= max_y:
            # Collect all intersection intervals from all polygons at this Y
            all_intervals = []
            
            for polygon in polygons:
                poly_xs = self.get_scanline_intersections(y, polygon)
                if len(poly_xs) >= 2:
                    # Add intervals for this polygon
                    for i in range(0, len(poly_xs) - 1, 2):
                        all_intervals.append((poly_xs[i], poly_xs[i + 1], polygon))
            
            if not all_intervals:
                y += self.line_spacing
                continue
            
            # Find leftmost and rightmost points
            all_xs = []
            for start, end, _ in all_intervals:
                all_xs.extend([start, end])
            
            leftmost = min(all_xs)
            rightmost = max(all_xs)
            
            # Build path with even-odd rule
            path = []
            
            if direction > 0:
                # Left to right
                current_x = leftmost
                
                # Create transition events (polygon boundaries)
                transitions = []
                for start, end, polygon in all_intervals:
                    transitions.append((start, 'enter', polygon))
                    transitions.append((end, 'exit', polygon))
                
                transitions.sort(key=lambda t: t[0])
                
                # Initialize count: count polygons that contain a point just to the left of leftmost
                # This handles the case where leftmost is exactly on a boundary
                epsilon = 0.0001
                test_x = leftmost - epsilon if leftmost < rightmost else leftmost
                inside_count = 0
                for start, end, polygon in all_intervals:
                    if start <= test_x < end:
                        inside_count += 1
                
                # Process all transitions at leftmost to get correct initial count
                for x, event_type, polygon in transitions:
                    if abs(x - leftmost) < 0.0001:  # At leftmost
                        if event_type == 'enter':
                            inside_count += 1
                        elif event_type == 'exit':
                            inside_count -= 1
                
                # Set initial laser state
                initial_laser_on = (inside_count % 2 == 0)
                path.append((Point(current_x, y), initial_laser_on))
                
                # Process remaining transitions
                for x, event_type, polygon in transitions:
                    if abs(x - leftmost) < 0.0001:  # Already processed
                        continue
                    
                    if x <= current_x:  # Shouldn't happen, but handle it
                        continue
                    
                    # Move to this transition point
                    # Update count first (we're crossing the boundary)
                    if event_type == 'enter':
                        inside_count += 1
                    elif event_type == 'exit':
                        inside_count -= 1
                    
                    # Determine laser state AFTER crossing this boundary
                    # even count = on, odd count = off
                    laser_on = (inside_count % 2 == 0)
                    
                    path.append((Point(x, y), laser_on))
                    current_x = x
                
                if current_x < rightmost:
                    # Check final state at rightmost
                    final_laser_on = (inside_count % 2 == 0)
                    path.append((Point(rightmost, y), final_laser_on))
            
            else:
                # Right to left
                current_x = rightmost
                
                transitions = []
                for start, end, polygon in all_intervals:
                    transitions.append((start, 'enter', polygon))
                    transitions.append((end, 'exit', polygon))
                
                transitions.sort(key=lambda t: t[0], reverse=True)
                
                # Initialize count: count polygons that contain a point just to the right of rightmost
                # This handles the case where rightmost is exactly on a boundary
                epsilon = 0.0001
                test_x = rightmost + epsilon if rightmost > leftmost else rightmost
                inside_count = 0
                for start, end, polygon in all_intervals:
                    if start <= test_x < end:
                        inside_count += 1
                
                # Process all transitions at rightmost to get correct initial count
                for x, event_type, polygon in transitions:
                    if abs(x - rightmost) < 0.0001:  # At rightmost
                        # For right-to-left: exit (right edge) means entering, enter (left edge) means exiting
                        if event_type == 'exit':  # Right edge - we're entering this polygon
                            inside_count += 1
                        elif event_type == 'enter':  # Left edge - we're exiting this polygon
                            inside_count -= 1
                
                # Set initial laser state
                initial_laser_on = (inside_count % 2 == 0)
                path.append((Point(current_x, y), initial_laser_on))
                
                # Process remaining transitions
                for x, event_type, polygon in transitions:
                    if abs(x - rightmost) < 0.0001:  # Already processed
                        continue
                    
                    if x >= current_x:  # Shouldn't happen, but handle it
                        continue
                    
                    # Move to this transition point
                    # Update count first (we're crossing the boundary)
                    # For right-to-left: exit (right edge) means entering, enter (left edge) means exiting
                    if event_type == 'exit':  # Right edge - entering polygon
                        inside_count += 1
                    elif event_type == 'enter':  # Left edge - exiting polygon
                        inside_count -= 1
                    
                    # Determine laser state AFTER crossing this boundary
                    laser_on = (inside_count % 2 == 0)
                    
                    path.append((Point(x, y), laser_on))
                    current_x = x
                
                if current_x > leftmost:
                    # Check final state at leftmost
                    final_laser_on = (inside_count % 2 == 0)
                    path.append((Point(leftmost, y), final_laser_on))
            
            if path:
                scanlines.append(path)
            
            direction *= -1  # Alternate direction for efficiency
            y += self.line_spacing
        
        return scanlines


class GCodeGenerator:
    """Generate GRBL-compatible laser G-code"""
    
    def __init__(self, feed_rate: int = 3000, laser_power: int = 1000, 
                 travel_speed: int = 6000, line_numbers: bool = False):
        """
        Initialize G-code generator
        
        Args:
            feed_rate: Engraving speed in mm/min
            laser_power: Laser power (S value, typically 0-1000)
            travel_speed: Rapid travel speed in mm/min
            line_numbers: Add line numbers to G-code output
        """
        self.feed_rate = feed_rate
        self.laser_power = laser_power
        self.travel_speed = travel_speed
        self.line_numbers = line_numbers
        self.gcode_lines = []
        self.current_position = None
        self.line_counter = 10  # Start at N10
    
    def add_line(self, line: str):
        """Add a G-code line with optional line number"""
        if self.line_numbers and line.strip() and not line.strip().startswith(';'):
            # Add line number to non-comment, non-empty lines
            line = f"N{self.line_counter} {line}"
            self.line_counter += 10
        self.gcode_lines.append(line)
    
    def add_header(self):
        """Add G-code header"""
        self.add_line("G21")
        self.add_line("G90")
        self.add_line("M4")
        self.add_line("S0")
        self.add_line(f"F{self.feed_rate}")
        self.add_line("")
    
    def add_footer(self):
        """Add G-code footer"""
        self.add_line("")
        self.add_line("M5")
        self.add_line("G0 X0 Y0")
        self.add_line("M2")
    
    def move_to(self, point: Point, laser_on: bool = False):
        """
        Move to a point
        
        Args:
            point: Destination point
            laser_on: Whether laser should be on during move
        """
        if laser_on:
            self.add_line(f"G1 X{point.x:.3f} Y{point.y:.3f} S{self.laser_power}")
        else:
            self.add_line(f"G1 X{point.x:.3f} Y{point.y:.3f} S0")
        
        self.current_position = point
    
    def engrave_scanline(self, path: List[Tuple[Point, bool]]):
        """
        Engrave a continuous scanline with laser modulation
        
        Args:
            path: List of (point, laser_on) tuples defining the path
        """
        if not path:
            return
        
        # Execute the continuous path with laser modulation
        prev_point = None
        for point, laser_on in path:
            # Skip duplicate consecutive points
            if prev_point and abs(point.x - prev_point.x) < 0.001 and abs(point.y - prev_point.y) < 0.001:
                continue
            
            self.move_to(point, laser_on=laser_on)
            prev_point = point
    
    def engrave_polygon(self, polygon: Polygon, holes: List[Polygon], 
                       raster_engine: RasterEngine):
        """
        Engrave a complete polygon using raster strategy
        
        Args:
            polygon: Polygon to engrave
            holes: List of hole polygons to mask
            raster_engine: Raster engine for scanline generation
        """
        # Generate scanlines with continuous paths
        scanlines = raster_engine.generate_scanlines(polygon, holes)
        
        # Engrave each scanline as a continuous path
        for scanline in scanlines:
            self.engrave_scanline(scanline)
        
        # Turn off laser after polygon
        if self.current_position:
            self.add_line("S0")
        
        self.add_line("")
    
    def engrave_all_polygons_even_odd(self, polygons: List[Polygon], 
                                      raster_engine: RasterEngine):
        """
        Engrave all polygons using even-odd fill rule
        
        Args:
            polygons: List of all polygons to engrave
            raster_engine: Raster engine for scanline generation
        """
        # Generate scanlines using even-odd rule
        scanlines = raster_engine.generate_scanlines_even_odd(polygons)
        
        # Engrave each scanline as a continuous path
        for scanline in scanlines:
            self.engrave_scanline(scanline)
        
        # Turn off laser after all polygons
        if self.current_position:
            self.add_line("S0")
        
        self.add_line("")
    
    def optimize_polygon_order(self, polygons: List[Polygon]) -> List[int]:
        """
        Optimize polygon processing order using nearest neighbor
        
        Returns:
            List of polygon indices in optimized order
        """
        if not polygons:
            return []
        
        unvisited = set(range(len(polygons)))
        order = []
        current_pos = Point(0, 0)
        
        while unvisited:
            # Find nearest polygon
            nearest_idx = min(unvisited, 
                            key=lambda i: current_pos.distance_to(polygons[i].centroid()))
            order.append(nearest_idx)
            unvisited.remove(nearest_idx)
            current_pos = polygons[nearest_idx].centroid()
        
        return order
    
    def build_object_groups(self, polygons: List[Polygon]) -> List[List[int]]:
        """
        Build groups of polygons that belong to the same object
        
        An object is a top-level polygon (not contained by any other) and all
        polygons that are nested inside it (at any depth level).
        
        Returns:
            List of object groups, where each group is a list of polygon indices
        """
        n = len(polygons)
        containment_map = {}  # Maps child index to parent index
        
        # Build containment relationships (regardless of winding)
        for i in range(n):
            parent = polygons[i]
            for j in range(n):
                if i == j:
                    continue
                child = polygons[j]
                
                # Check if child is inside parent
                inside_count = 0
                total_points = len(child.points)
                
                for point in child.points:
                    if parent.is_point_inside(point):
                        inside_count += 1
                
                if inside_count > total_points / 2:
                    # Verify parent is not inside child
                    parent_inside_child = 0
                    for point in parent.points:
                        if child.is_point_inside(point):
                            parent_inside_child += 1
                    
                    if parent_inside_child <= len(parent.points) / 2:
                        # child (j) is contained by parent (i)
                        # If child already has a parent, keep the most direct one
                        if j not in containment_map:
                            containment_map[j] = i
                        else:
                            # Check if existing parent is contained by current parent
                            existing_parent = containment_map[j]
                            existing_parent_inside_current = 0
                            for point in polygons[existing_parent].points:
                                if parent.is_point_inside(point):
                                    existing_parent_inside_current += 1
                            
                            if existing_parent_inside_current > len(polygons[existing_parent].points) / 2:
                                # Current parent (i) contains existing parent, so it's more direct
                                containment_map[j] = i
                            # Otherwise, keep existing parent (it's more direct)
        
        # Find top-level polygons (not contained by any other)
        # A polygon is top-level if it's not a child in containment_map
        top_level_indices = [i for i in range(n) if i not in containment_map]
        
        # Build object groups: for each top-level polygon, collect all its descendants
        object_groups = []
        for top_idx in top_level_indices:
            group = [top_idx]
            # Find all polygons contained by this top-level (directly or indirectly)
            # Use iterative approach to find all descendants
            to_check = [top_idx]
            checked = set()
            
            while to_check:
                current = to_check.pop(0)
                if current in checked:
                    continue
                checked.add(current)
                
                # Find all direct children of current
                for child_idx, parent_idx in containment_map.items():
                    if parent_idx == current and child_idx not in checked:
                        group.append(child_idx)
                        to_check.append(child_idx)
            
            object_groups.append(group)
        
        return object_groups
    
    def build_polygon_hierarchy(self, polygons: List[Polygon]) -> dict:
        """
        Build hierarchy of polygons to identify which are holes in which
        
        Uses winding order to distinguish holes from solid features:
        - CCW (positive area) = solid feature to engrave
        - CW (negative area) = hole to skip
        
        Returns:
            Dictionary mapping polygon index to list of hole indices
        """
        hierarchy = {}
        n = len(polygons)
        
        # For each polygon, find which other polygons it contains
        for i in range(n):
            parent = polygons[i]
            contained = []
            
            for j in range(n):
                if i == j:
                    continue
                
                child = polygons[j]
                
                # Check if child is inside parent by testing multiple points
                # A polygon is inside another if most of its vertices are inside
                inside_count = 0
                total_points = len(child.points)
                
                for point in child.points:
                    if parent.is_point_inside(point):
                        inside_count += 1
                
                # If more than half of child's vertices are inside parent, it's contained
                if inside_count > total_points / 2:
                    # Also verify that parent is not inside child
                    parent_inside_child = 0
                    for point in parent.points:
                        if child.is_point_inside(point):
                            parent_inside_child += 1
                    
                    # Parent should not be mostly inside child
                    if parent_inside_child <= len(parent.points) / 2:
                        # Only treat as hole if child has negative area (CW winding)
                        # Positive area (CCW) means it's a solid feature to engrave
                        child_area = child.signed_area()
                        if child_area < 0:
                            # This is a hole (CW winding)
                            contained.append(j)
                        # If child_area >= 0, it's a solid feature, not a hole
            
            hierarchy[i] = contained
        
        # Now identify direct children (holes) vs grandchildren
        # A direct child is one that's not contained by any other child
        direct_holes = {}
        
        for parent_idx, children in hierarchy.items():
            direct_children = []
            
            for child_idx in children:
                # Check if this child is contained by any other child
                is_direct = True
                for other_child_idx in children:
                    if child_idx != other_child_idx:
                        # If other_child contains this child, it's not direct
                        if child_idx in hierarchy.get(other_child_idx, []):
                            is_direct = False
                            break
                
                if is_direct:
                    direct_children.append(child_idx)
            
            direct_holes[parent_idx] = direct_children
        
        return direct_holes
    
    def generate(self, polygons: List[Polygon], raster_engine: RasterEngine) -> str:
        """
        Generate complete G-code for all polygons using even-odd fill rule
        
        Processes objects one by one. For each object (top-level polygon + all nested children),
        uses even-odd fill rule considering all polygons in that object together.
        
        Even-odd rule: laser on when inside even number of polygons (0, 2, 4...),
                       laser off when inside odd number of polygons (1, 3, 5...)
        
        Args:
            polygons: List of polygons to engrave
            raster_engine: Raster engine configuration
        
        Returns:
            Complete G-code as string
        """
        self.gcode_lines = []
        self.current_position = None
        
        # Add header
        self.add_header()
        
        # Build object groups (each object is a top-level polygon with all its nested children)
        object_groups = self.build_object_groups(polygons)
        
        # Optimize processing order of objects
        top_level_polygons = [polygons[group[0]] for group in object_groups]
        order = self.optimize_polygon_order(top_level_polygons)
        ordered_groups = [object_groups[i] for i in order]
        
        # Process each object separately
        for group in ordered_groups:
            # Get all polygons in this object
            object_polygons = [polygons[i] for i in group]
            
            # Process this object using even-odd fill rule
            # All polygons in the object are considered together for even-odd calculation
            self.engrave_all_polygons_even_odd(object_polygons, raster_engine)
        
        # Add footer
        self.add_footer()
        
        return '\n'.join(self.gcode_lines)


def main():
    """Main entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(
        description='Convert SVG polygons to laser engraving G-code'
    )
    parser.add_argument('input', help='Input SVG file')
    parser.add_argument('-o', '--output', help='Output G-code file', required=True)
    parser.add_argument('-s', '--spacing', type=float, default=0.1,
                       help='Line spacing in mm (default: 0.1)')
    parser.add_argument('-f', '--feed-rate', type=int, default=3000,
                       help='Feed rate in mm/min (default: 3000)')
    parser.add_argument('-p', '--power', type=int, default=1000,
                       help='Laser power S value (default: 1000)')
    parser.add_argument('-t', '--travel-speed', type=int, default=6000,
                       help='Travel speed in mm/min (default: 6000)')
    parser.add_argument('--scale', type=float, default=1.0,
                       help='Scale factor (default: 1.0, e.g., 2.0 = 2x bigger)')
    parser.add_argument('-x', '--width', type=float, default=None,
                       help='Workspace width in mm (centers design horizontally)')
    parser.add_argument('-y', '--height', type=float, default=None,
                       help='Workspace height in mm (centers design vertically)')
    parser.add_argument('--line-numbers', action='store_true',
                       help='Add line numbers to G-code output (N10, N20, ...)')
    
    args = parser.parse_args()
    
    print(f"Parsing SVG: {args.input}")
    polygons = SVGParser.parse_svg(args.input)
    print(f"Found {len(polygons)} polygons")
    
    # Get original dimensions
    min_x, min_y, max_x, max_y = SVGParser.get_bounding_box(polygons)
    original_width = max_x - min_x
    original_height = max_y - min_y
    print(f"Original size: {original_width:.2f} x {original_height:.2f} mm")
    
    # Step 1: Apply scale if not default
    if args.scale != 1.0:
        polygons = SVGParser.scale_polygons(polygons, args.scale)
        min_x, min_y, max_x, max_y = SVGParser.get_bounding_box(polygons)
        scaled_width = max_x - min_x
        scaled_height = max_y - min_y
        print(f"Scaled to: {scaled_width:.2f} x {scaled_height:.2f} mm (scale: {args.scale}x)")
    
    # Step 2: Center in workspace if dimensions specified
    if args.width or args.height:
        polygons = SVGParser.center_in_dimensions(polygons, args.width, args.height)
        
        if args.width and args.height:
            print(f"Centered in: {args.width:.2f} x {args.height:.2f} mm workspace")
        elif args.width:
            print(f"Centered horizontally in: {args.width:.2f} mm width")
        elif args.height:
            print(f"Centered vertically in: {args.height:.2f} mm height")
    
    print(f"\nGenerating G-code...")
    if args.scale != 1.0:
        print(f"  - Scale: {args.scale}x")
    print(f"  - Line spacing: {args.spacing} mm")
    print(f"  - Feed rate: {args.feed_rate} mm/min")
    print(f"  - Laser power: {args.power}")
    if args.line_numbers:
        print(f"  - Line numbers: enabled")
    
    raster = RasterEngine(line_spacing=args.spacing)
    generator = GCodeGenerator(
        feed_rate=args.feed_rate,
        laser_power=args.power,
        travel_speed=args.travel_speed,
        line_numbers=args.line_numbers
    )
    
    gcode = generator.generate(polygons, raster)
    
    # Write output
    with open(args.output, 'w') as f:
        f.write(gcode)
    
    print(f"\nG-code written to: {args.output}")
    print(f"Total lines: {len(gcode.splitlines())}")
    print("\nDone!")


if __name__ == '__main__':
    main()