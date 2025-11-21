#!/usr/bin/env python3
"""
Interactive Zone Drawing Tool - Draw zones directly on video frame

Controls:
- LEFT CLICK: Add point to current polygon
- RIGHT CLICK: Complete current polygon
- 'r': Reset current polygon
- 'u': Undo last polygon
- 'c': Clear all polygons
- 's': Save and quit
- 'q': Quit without saving
"""

import cv2
import json
import numpy as np
import sys
import os


class InteractiveZoneDrawer:
    def __init__(self, video_path, output_json="zones.json"):
        self.video_path = video_path
        self.output_json = output_json
        
        # Open video and get first frame
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise ValueError(f"Cannot open video: {video_path}")
        
        ret, frame = cap.read()
        cap.release()
        
        if not ret:
            raise ValueError("Cannot read first frame from video")
        
        self.original_frame = frame.copy()
        self.frame = frame.copy()
        self.height, self.width = frame.shape[:2]
        
        # State
        self.polygons = []
        self.polygon_names = []
        self.current_polygon = []
        
        # Colors for zones
        self.colors = [
            (0, 255, 0),      # Green
            (0, 0, 255),      # Red
            (255, 255, 0),    # Cyan
            (255, 0, 255),    # Magenta
            (0, 255, 255),    # Yellow
            (255, 128, 0),    # Orange
        ]
        
        print("\n" + "="*70)
        print("INTERACTIVE ZONE DRAWING TOOL")
        print("="*70)
        print(f"\nVideo: {video_path}")
        print(f"Resolution: {self.width}x{self.height}")
        print("\n📝 INSTRUCTIONS:")
        print("  LEFT CLICK  : Add point to polygon")
        print("  RIGHT CLICK : Complete polygon (need 3+ points)")
        print("  'r' : Reset current polygon")
        print("  'u' : Undo last completed polygon")
        print("  'n' : Rename last zone")
        print("  'c' : Clear all polygons")
        print("  's' : Save zones and quit")
        print("  'q' : Quit without saving")
        print("\n💡 SUGGESTED ZONES:")
        print("  1. Customer Queue Zone (where customers wait)")
        print("  2. Cash Desk/Service Zone (where service happens)")
        print("  3. Worker Zone (behind counter, staff area)")
        print("  4. Exit Zone (where customers leave)")
        print("="*70 + "\n")
    
    def mouse_callback(self, event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            # Add point
            self.current_polygon.append([x, y])
            print(f"  Point added: ({x}, {y}) - Total points: {len(self.current_polygon)}")
            self.redraw()
            
        elif event == cv2.EVENT_RBUTTONDOWN:
            # Complete polygon
            if len(self.current_polygon) >= 3:
                print(f"\n✓ Polygon with {len(self.current_polygon)} points ready to save")
                zone_name = self.get_zone_name()
                self.polygons.append(self.current_polygon.copy())
                self.polygon_names.append(zone_name)
                print(f"✓ Zone '{zone_name}' saved!\n")
                self.current_polygon = []
                self.redraw()
            else:
                print("⚠️  Need at least 3 points to create a polygon")
    
    def get_zone_name(self):
        """Get zone name - automatically named"""
        zone_num = len(self.polygons) + 1
        
        # Auto-assign names based on zone number
        suggestions = {
            1: "Customer Queue",
            2: "Cash Desk",
            3: "Worker Zone",
            4: "Exit Zone"
        }
        
        return suggestions.get(zone_num, f"Zone {zone_num}")
    
    def redraw(self):
        """Redraw frame with all polygons"""
        self.frame = self.original_frame.copy()
        
        # Draw completed polygons
        for idx, (polygon, name) in enumerate(zip(self.polygons, self.polygon_names)):
            color = self.colors[idx % len(self.colors)]
            pts = np.array(polygon, dtype=np.int32)
            
            # Fill with transparency
            overlay = self.frame.copy()
            cv2.fillPoly(overlay, [pts], color)
            self.frame = cv2.addWeighted(self.frame, 0.7, overlay, 0.3, 0)
            
            # Draw outline
            cv2.polylines(self.frame, [pts], True, color, 3)
            
            # Draw points
            for point in polygon:
                cv2.circle(self.frame, tuple(point), 5, color, -1)
            
            # Zone label
            centroid = pts.mean(axis=0).astype(int)
            label = f"Zone {idx+1}: {name}"
            
            # Background for text
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
            cv2.rectangle(self.frame, (centroid[0]-10, centroid[1]-th-10),
                         (centroid[0]+tw+10, centroid[1]+5), (0, 0, 0), -1)
            cv2.putText(self.frame, label, (centroid[0], centroid[1]),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        
        # Draw current polygon being drawn
        if self.current_polygon:
            color = (255, 255, 255)  # White for current
            
            # Draw points
            for point in self.current_polygon:
                cv2.circle(self.frame, tuple(point), 7, color, -1)
                cv2.circle(self.frame, tuple(point), 8, (0, 0, 0), 2)
            
            # Draw lines
            if len(self.current_polygon) > 1:
                for i in range(len(self.current_polygon) - 1):
                    cv2.line(self.frame, tuple(self.current_polygon[i]),
                            tuple(self.current_polygon[i+1]), color, 2)
                
                # Close polygon preview if 3+ points
                if len(self.current_polygon) >= 3:
                    cv2.line(self.frame, tuple(self.current_polygon[-1]),
                            tuple(self.current_polygon[0]), (255, 255, 0), 2)
        
        # Status bar
        status = f"Zones: {len(self.polygons)} | Current points: {len(self.current_polygon)}"
        cv2.rectangle(self.frame, (0, 0), (self.width, 40), (0, 0, 0), -1)
        cv2.putText(self.frame, status, (10, 25),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        
        # Instructions
        instructions = "LEFT CLICK: Add point | RIGHT CLICK: Complete | 's': Save | 'q': Quit"
        cv2.rectangle(self.frame, (0, self.height-35), (self.width, self.height), (0, 0, 0), -1)
        cv2.putText(self.frame, instructions, (10, self.height-10),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        
        cv2.imshow("Draw Zones - Click to add points", self.frame)
    
    def run(self):
        """Main loop"""
        cv2.namedWindow("Draw Zones - Click to add points")
        cv2.setMouseCallback("Draw Zones - Click to add points", self.mouse_callback)
        
        self.redraw()
        
        while True:
            key = cv2.waitKey(1) & 0xFF
            
            if key == ord('q'):
                print("\n❌ Cancelled - no zones saved")
                break
            
            elif key == ord('s'):
                if len(self.polygons) > 0:
                    self.save_zones()
                    break
                else:
                    print("\n⚠️  No zones to save. Draw at least one zone.")
            
            elif key == ord('r'):
                if self.current_polygon:
                    print(f"\n🔄 Reset current polygon ({len(self.current_polygon)} points cleared)")
                    self.current_polygon = []
                    self.redraw()
            
            elif key == ord('u'):
                if self.polygons:
                    removed_name = self.polygon_names.pop()
                    self.polygons.pop()
                    print(f"\n⏪ Removed zone: '{removed_name}'")
                    self.redraw()
            
            elif key == ord('n'):
                if self.polygon_names:
                    print(f"\n📝 Renaming zone: '{self.polygon_names[-1]}'")
                    new_name = input("  Enter new name: ").strip()
                    if new_name:
                        old_name = self.polygon_names[-1]
                        self.polygon_names[-1] = new_name
                        print(f"✓ Renamed '{old_name}' → '{new_name}'")
                        self.redraw()
            
            elif key == ord('c'):
                if self.polygons or self.current_polygon:
                    print("\n⚠️  Press 'c' again within 2 seconds to clear all zones...")
                    if cv2.waitKey(2000) & 0xFF == ord('c'):
                        self.polygons = []
                        self.polygon_names = []
                        self.current_polygon = []
                        print("✓ All zones cleared")
                        self.redraw()
                    else:
                        print("✓ Cancelled")
        
        cv2.destroyAllWindows()
    
    def play_result_video(self, result_video_path):
        """Play the result video using OpenCV"""
        cap = cv2.VideoCapture(result_video_path)
        if not cap.isOpened():
            print(f"\n❌ Error: Cannot open result video: {result_video_path}")
            return

        print(f"\n🎥 Playing result video: {result_video_path}")
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            cv2.imshow("Result Video", frame)
            if cv2.waitKey(30) & 0xFF == ord('q'):
                break

        cap.release()
        cv2.destroyAllWindows()

    def save_zones(self):
        """Save zones to JSON and play result video"""
        config = {
            "zones": []
        }

        for polygon, name in zip(self.polygons, self.polygon_names):
            config["zones"].append({
                "name": name,
                "polygon": polygon
            })

        # Save to file
        with open(self.output_json, 'w') as f:
            json.dump(config, f, indent=2)

        print("\n" + "="*70)
        print("✓ ZONES SAVED SUCCESSFULLY")
        print("="*70)
        print(f"\nFile: {self.output_json}")
        print(f"Total zones: {len(self.polygons)}\n")

        for idx, (name, polygon) in enumerate(zip(self.polygon_names, self.polygons)):
            print(f"  Zone {idx+1}: {name}")
            print(f"    Points: {len(polygon)}")

            # Calculate bounds
            xs = [p[0] for p in polygon]
            ys = [p[1] for p in polygon]
            print(f"    Bounds: X[{min(xs)}-{max(xs)}], Y[{min(ys)}-{max(ys)}]")
            print(f"    Size: {max(xs)-min(xs)}x{max(ys)-min(ys)}px\n")

        print("="*70)
        print("\n💡 Next steps:")
        print("  1. Review zones.json to verify")
        print("  2. Run: python3 hybrid_monitor.py")
        print("  3. Specify worker zones in the script if needed")
        print("="*70 + "\n")

        # Play the result video
        result_video_path = self.video_path.replace(".mp4", "_output.mp4")
        self.play_result_video(result_video_path)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("\n❌ Error: No video file specified")
        print("\nUsage:")
        print("  python3 draw_zones.py <video_path> [output_json]")
        print("\nExample:")
        print("  python3 draw_zones.py test/queue_1.mp4")
        print("  python3 draw_zones.py test/queue_1.mp4 my_zones.json")
        sys.exit(1)
    
    video_path = sys.argv[1]
    output_json = sys.argv[2] if len(sys.argv) > 2 else "zones.json"
    
    if not os.path.exists(video_path):
        print(f"\n❌ Error: Video file not found: {video_path}")
        sys.exit(1)
    
    try:
        drawer = InteractiveZoneDrawer(video_path, output_json)
        drawer.run()
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
