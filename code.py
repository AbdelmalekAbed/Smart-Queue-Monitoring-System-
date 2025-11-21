from dotenv import load_dotenv
import os

load_dotenv()
api_key = os.getenv("ROBOFLOW_API_KEY")

# Suppress unnecessary model warnings
os.environ.setdefault("PALIGEMMA_ENABLED", "False")
os.environ.setdefault("FLORENCE2_ENABLED", "False")
os.environ.setdefault("QWEN_2_5_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_SAM_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_SAM2_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_CLIP_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_GAZE_ENABLED", "False")
os.environ.setdefault("SMOLVLM2_ENABLED", "False")
os.environ.setdefault("DEPTH_ESTIMATION_ENABLED", "False")
os.environ.setdefault("MOONDREAM2_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_TROCR_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_GROUNDINGDINO_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_YOLO_WORLD_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_PE_ENABLED", "False")

import json
from typing import List, Dict, Optional, Tuple
from collections import defaultdict
from dataclasses import dataclass
import cv2
import numpy as np
import supervision as sv
from inference import get_model

# -------------------- Classe de données pour les parcours --------------------
@dataclass
class Journey:
    """Représente le parcours complet d'une personne."""
    tracker_id: int
    entry_frame: int
    entry_time: float
    exit_frame: Optional[int] = None
    exit_time: Optional[float] = None
    total_wait_time: Optional[float] = None
    status: str = 'active'  # active, completed, lost
    zone_transitions: List[Tuple[int, int]] = None  # [(zone_idx, frame), ...]
    
    def __post_init__(self):
        if self.zone_transitions is None:
            self.zone_transitions = []

# -------------------- Classe ultra-précise ZoneDwellTimer --------------------
class PrecisionZoneDwellTimer:
    """
    Système de tracking ultra-précis pour mesurer le temps d'attente réel.
    Suit chaque personne depuis l'entrée jusqu'à la sortie de la caisse.
    """

    def __init__(self, zones: List[sv.PolygonZone], zone_names: List[str], fps: float):
        self.zones = zones
        self.zone_names = zone_names
        self.fps = fps
        
        # Configuration de précision
        self.entry_confirmation_frames = 5  # Frames pour confirmer entrée
        self.exit_confirmation_frames = 8   # Frames pour confirmer sortie
        self.min_detection_confidence = 0.45  # Confidence minimale
        
        # Tracking actif par zone
        self.zone_trackers: Dict[int, Dict[int, int]] = {i: {} for i in range(len(zones))}
        
        # Compteurs de confirmation
        self.entry_candidates: Dict[int, Dict[int, int]] = {i: defaultdict(int) for i in range(len(zones))}
        self.exit_candidates: Dict[int, Dict[int, int]] = {i: defaultdict(int) for i in range(len(zones))}
        
        # Parcours de toutes les personnes
        self.journeys: Dict[int, Journey] = {}
        
        # Parcours complétés (entrée -> sortie caisse)
        self.completed_journeys: List[Journey] = []
        
        # Pour détecter les re-entrées et éviter les doublons
        self.seen_tracker_ids: set = set()
        
        # Statistiques en temps réel
        self.current_frame = 0
        
    def _is_valid_detection(self, detections: sv.Detections, idx: int) -> bool:
        """Vérifie si une détection est valide pour le tracking."""
        if hasattr(detections, 'confidence') and detections.confidence is not None:
            return detections.confidence[idx] >= self.min_detection_confidence
        return True
    
    def _get_detection_center(self, bbox: np.ndarray) -> Tuple[int, int]:
        """Calcule le centre du bounding box pour un tracking plus précis."""
        x1, y1, x2, y2 = bbox
        center_x = int((x1 + x2) / 2)
        center_y = int((y1 + y2) / 2)
        return center_x, center_y
    
    def update(self, detections: sv.Detections, frame_id: int) -> Dict:
        """
        Mise à jour ultra-précise du tracking.
        Retourne les statistiques en temps réel.
        """
        self.current_frame = frame_id
        
        for zone_idx, zone in enumerate(self.zones):
            # Déterminer quels trackers sont dans la zone
            in_zone_mask = zone.trigger(detections)
            tracker_ids_in_zone = set()
            
            # Filtrer par confiance et récupérer les centres
            for idx, (tid, in_zone) in enumerate(zip(detections.tracker_id, in_zone_mask)):
                if in_zone and self._is_valid_detection(detections, idx):
                    tracker_ids_in_zone.add(tid)
            
            current_confirmed = set(self.zone_trackers[zone_idx].keys())
            
            # ========== GESTION DES ENTRÉES ==========
            for tid in tracker_ids_in_zone:
                # Reset compteur de sortie si la personne est présente
                if tid in self.exit_candidates[zone_idx]:
                    del self.exit_candidates[zone_idx][tid]
                
                # Incrémenter compteur d'entrée
                if tid not in current_confirmed:
                    self.entry_candidates[zone_idx][tid] += 1
                    
                    # CONFIRMATION D'ENTRÉE
                    if self.entry_candidates[zone_idx][tid] >= self.entry_confirmation_frames:
                        self.zone_trackers[zone_idx][tid] = frame_id
                        
                        # Zone 0 = ENTRÉE dans la file d'attente
                        if zone_idx == 0:
                            if tid not in self.journeys:
                                # Nouveau parcours
                                self.journeys[tid] = Journey(
                                    tracker_id=tid,
                                    entry_frame=frame_id,
                                    entry_time=frame_id / self.fps,
                                    zone_transitions=[(0, frame_id)],
                                    status='in_queue'
                                )
                                self.seen_tracker_ids.add(tid)
                        
                        # Dernière zone = CAISSE
                        elif zone_idx == len(self.zones) - 1:
                            if tid in self.journeys:
                                self.journeys[tid].zone_transitions.append((zone_idx, frame_id))
                                self.journeys[tid].status = 'at_checkout'
                        
                        # Reset compteur d'entrée
                        del self.entry_candidates[zone_idx][tid]
            
            # ========== GESTION DES SORTIES ==========
            for tid in current_confirmed:
                if tid not in tracker_ids_in_zone:
                    # Incrémenter compteur de sortie
                    self.exit_candidates[zone_idx][tid] += 1
                    
                    # CONFIRMATION DE SORTIE
                    if self.exit_candidates[zone_idx][tid] >= self.exit_confirmation_frames:
                        # SORTIE DE LA CAISSE = FIN DU PARCOURS
                        if zone_idx == len(self.zones) - 1 and tid in self.journeys:
                            journey = self.journeys[tid]
                            journey.exit_frame = frame_id
                            journey.exit_time = frame_id / self.fps
                            journey.total_wait_time = (frame_id - journey.entry_frame) / self.fps
                            journey.status = 'completed'
                            
                            # Ajouter aux parcours complétés
                            self.completed_journeys.append(journey)
                        
                        # Retirer de la zone
                        del self.zone_trackers[zone_idx][tid]
                        del self.exit_candidates[zone_idx][tid]
                        
                        # Reset compteur d'entrée si existant
                        if tid in self.entry_candidates[zone_idx]:
                            del self.entry_candidates[zone_idx][tid]
        
        # Calculer et retourner les statistiques
        return self._compute_precise_statistics(frame_id)
    
    def _compute_precise_statistics(self, frame_id: int) -> Dict:
        """
        Calcule les statistiques ultra-précises.
        Focus sur le temps d'attente moyen RÉEL.
        """
        
        # Personnes actuellement dans la file (zone 0)
        queue_count = len(self.zone_trackers.get(0, {}))
        
        # Personnes à la caisse
        last_zone_idx = len(self.zones) - 1
        checkout_count = len(self.zone_trackers.get(last_zone_idx, {})) if len(self.zones) > 1 else 0
        
        # ========== CALCUL DU TEMPS D'ATTENTE MOYEN ==========
        # Utilise UNIQUEMENT les parcours complétés (entrée -> sortie caisse)
        completed_wait_times = [j.total_wait_time for j in self.completed_journeys if j.total_wait_time is not None]
        
        if completed_wait_times:
            avg_wait_time = np.mean(completed_wait_times)
            median_wait_time = np.median(completed_wait_times)
            std_wait_time = np.std(completed_wait_times)
            min_wait_time = np.min(completed_wait_times)
            max_wait_time = np.max(completed_wait_times)
            
            # Calculer percentiles pour analyse avancée
            percentile_25 = np.percentile(completed_wait_times, 25)
            percentile_75 = np.percentile(completed_wait_times, 75)
            percentile_90 = np.percentile(completed_wait_times, 90)
        else:
            avg_wait_time = 0
            median_wait_time = 0
            std_wait_time = 0
            min_wait_time = 0
            max_wait_time = 0
            percentile_25 = 0
            percentile_75 = 0
            percentile_90 = 0
        
        # Temps d'attente actuel pour chaque personne dans la file
        current_wait_times = []
        for tid, entry_frame in self.zone_trackers.get(0, {}).items():
            wait_time = (frame_id - entry_frame) / self.fps
            current_wait_times.append({
                'tracker_id': tid,
                'wait_time': wait_time,
                'entry_frame': entry_frame
            })
        
        # Personnes actives dans toutes les zones
        total_in_system = sum(len(trackers) for trackers in self.zone_trackers.values())
        
        # Taux de complétion
        total_seen = len(self.seen_tracker_ids)
        completion_rate = (len(self.completed_journeys) / total_seen * 100) if total_seen > 0 else 0
        
        return {
            # Comptages
            'queue_count': queue_count,
            'checkout_count': checkout_count,
            'total_in_system': total_in_system,
            'completed_count': len(self.completed_journeys),
            'total_tracked': total_seen,
            
            # Temps d'attente (parcours complétés uniquement)
            'avg_wait_time': avg_wait_time,
            'median_wait_time': median_wait_time,
            'std_wait_time': std_wait_time,
            'min_wait_time': min_wait_time,
            'max_wait_time': max_wait_time,
            
            # Percentiles
            'percentile_25': percentile_25,
            'percentile_75': percentile_75,
            'percentile_90': percentile_90,
            
            # Attentes actuelles
            'current_wait_times': current_wait_times,
            
            # Métriques de qualité
            'completion_rate': completion_rate,
            
            # Données brutes pour analyse
            'all_wait_times': completed_wait_times
        }

# -------------------- Chargement des zones --------------------
def load_zones_from_json(json_path: str) -> Tuple[List[sv.PolygonZone], List[str]]:
    """Charge les zones depuis un fichier JSON."""
    with open(json_path, 'r') as f:
        data = json.load(f)

    zones = []
    zone_names = []
    for zone_data in data.get("zones", []):
        polygon = np.array(zone_data["polygon"], dtype=np.int32)
        zone = sv.PolygonZone(polygon=polygon)
        zones.append(zone)
        zone_names.append(zone_data.get("name", f"Zone {len(zones)}"))
    
    return zones, zone_names

# -------------------- Affichage statistiques avancées --------------------
def draw_advanced_statistics(frame: np.ndarray, stats: Dict) -> np.ndarray:
    """
    Affiche les statistiques ultra-détaillées sur la frame.
    Focus sur la précision du temps d'attente moyen.
    """
    
    # Panneau principal - Plus large pour plus d'info
    overlay = frame.copy()
    cv2.rectangle(overlay, (10, 10), (550, 360), (20, 20, 20), -1)
    frame = cv2.addWeighted(overlay, 0.8, frame, 0.2, 0)
    
    y = 40
    line_h = 28
    
    # ========== TITRE ==========
    cv2.putText(frame, "=== ANALYSE TEMPS D'ATTENTE (HAUTE PRECISION) ===", 
                (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    y += line_h + 5
    
    # ========== COMPTAGES ==========
    cv2.putText(frame, f"File d'attente: {stats['queue_count']} personnes", 
                (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    y += line_h
    
    cv2.putText(frame, f"A la caisse: {stats['checkout_count']} personnes", 
                (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 100), 2)
    y += line_h
    
    cv2.putText(frame, f"Total dans systeme: {stats['total_in_system']}", 
                (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 200, 100), 2)
    y += line_h + 5
    
    # ========== TEMPS D'ATTENTE MOYEN (FOCUS PRINCIPAL) ==========
    if stats['completed_count'] > 0:
        # Ligne de séparation
        cv2.line(frame, (20, y-10), (530, y-10), (100, 100, 100), 1)
        
        # TEMPS MOYEN - Plus gros et en évidence
        cv2.putText(frame, f"TEMPS ATTENTE MOYEN: {stats['avg_wait_time']:.2f}s", 
                    (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 3)
        y += line_h + 3
        
        # Médiane
        cv2.putText(frame, f"Mediane: {stats['median_wait_time']:.2f}s", 
                    (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (150, 255, 150), 2)
        y += line_h
        
        # Min / Max
        cv2.putText(frame, f"Min: {stats['min_wait_time']:.2f}s  |  Max: {stats['max_wait_time']:.2f}s", 
                    (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 2)
        y += line_h
        
        # Écart-type
        cv2.putText(frame, f"Ecart-type: {stats['std_wait_time']:.2f}s", 
                    (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 2)
        y += line_h + 5
        
        # Percentiles
        cv2.putText(frame, f"P25: {stats['percentile_25']:.1f}s | P75: {stats['percentile_75']:.1f}s | P90: {stats['percentile_90']:.1f}s", 
                    (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 180, 255), 2)
        y += line_h + 5
        
        # Ligne de séparation
        cv2.line(frame, (20, y-10), (530, y-10), (100, 100, 100), 1)
    
    # ========== STATISTIQUES DE SUIVI ==========
    cv2.putText(frame, f"Parcours completes: {stats['completed_count']}/{stats['total_tracked']}", 
                (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 200, 0), 2)
    y += line_h
    
    cv2.putText(frame, f"Taux de completion: {stats['completion_rate']:.1f}%", 
                (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 150, 0), 2)
    y += line_h
    
    # Attente max actuelle
    if stats['current_wait_times']:
        max_current = max([w['wait_time'] for w in stats['current_wait_times']])
        cv2.putText(frame, f"Attente max actuelle: {max_current:.1f}s", 
                    (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 165, 255), 2)
    
    return frame

# -------------------- Distribution des temps (mini-graphique) --------------------
def draw_wait_time_distribution(frame: np.ndarray, wait_times: List[float], position: Tuple[int, int]) -> np.ndarray:
    """Dessine un mini-histogramme des temps d'attente."""
    if not wait_times or len(wait_times) < 2:
        return frame
    
    x_start, y_start = position
    width, height = 250, 120
    
    # Fond
    overlay = frame.copy()
    cv2.rectangle(overlay, (x_start, y_start), (x_start + width, y_start + height), (30, 30, 30), -1)
    frame = cv2.addWeighted(overlay, 0.8, frame, 0.2, 0)
    
    # Titre
    cv2.putText(frame, "Distribution", (x_start + 5, y_start + 20), 
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    
    # Créer histogramme
    bins = 10
    hist, bin_edges = np.histogram(wait_times, bins=bins)
    max_hist = max(hist) if max(hist) > 0 else 1
    
    bar_width = (width - 20) // bins
    for i, count in enumerate(hist):
        bar_height = int((count / max_hist) * (height - 40))
        x = x_start + 10 + i * bar_width
        y = y_start + height - 10 - bar_height
        cv2.rectangle(frame, (x, y), (x + bar_width - 2, y_start + height - 10), (0, 255, 100), -1)
    
    return frame

# -------------------- Fonction principale optimisée --------------------
def main(
    source_video_path: str,
    zone_configuration_path: str,
    model_id: str,
    confidence_threshold: float = 0.45,
    iou_threshold: float = 0.45,
    output_stats_path: Optional[str] = None,
    output_video_path: Optional[str] = None,
    show_distribution: bool = True
) -> None:
    """
    Fonction principale avec tracking ultra-précis.
    Optimisée pour calculer le temps d'attente moyen exact.
    """
    
    print("\n" + "="*70)
    print("SYSTÈME DE MESURE ULTRA-PRÉCIS DU TEMPS D'ATTENTE")
    print("="*70)
    
    # Charger le modèle
    print("\n[1/5] Chargement du modèle de détection...")
    model = get_model(model_id=model_id)
    print("✓ Modèle chargé")

    # Ouvrir la vidéo
    print("\n[2/5] Ouverture de la vidéo...")
    cap = cv2.VideoCapture(source_video_path)
    if not cap.isOpened():
        raise ValueError(f"Impossible d'ouvrir: {source_video_path}")

    frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    
    print(f"✓ Vidéo chargée: {frame_width}x{frame_height} @ {fps:.2f} FPS")
    print(f"  Durée estimée: {total_frames/fps:.1f}s ({total_frames} frames)")

    # Charger les zones
    print("\n[3/5] Chargement de la configuration des zones...")
    zones, zone_names = load_zones_from_json(zone_configuration_path)
    print(f"✓ {len(zones)} zones chargées:")
    for idx, name in enumerate(zone_names):
        print(f"  - Zone {idx}: {name}")

    # Initialiser les annotateurs
    print("\n[4/5] Initialisation du système de tracking...")
    box_annotator = sv.BoxAnnotator(thickness=2, color=sv.ColorPalette.DEFAULT)
    label_annotator = sv.LabelAnnotator(text_thickness=2, text_scale=0.6, text_padding=5)
    trace_annotator = sv.TraceAnnotator(thickness=2, trace_length=45)

    # ByteTrack avec paramètres ultra-optimisés
    byte_tracker = sv.ByteTrack(
        track_activation_threshold=0.45,
        lost_track_buffer=60,  # Plus long pour éviter les pertes
        minimum_matching_threshold=0.85,  # Plus strict
        frame_rate=fps
    )

    # Initialiser le timer de précision
    dwell_timer = PrecisionZoneDwellTimer(zones=zones, zone_names=zone_names, fps=fps)
    print("✓ Système de tracking initialisé")
    
    # Initialiser le VideoWriter si output_video_path fourni
    video_writer = None
    if output_video_path:
        os.makedirs(os.path.dirname(output_video_path) if os.path.dirname(output_video_path) else '.', exist_ok=True)
        # Try multiple codecs
        fourcc_candidates = [('mp4v', '.mp4'), ('XVID', '.avi'), ('MJPG', '.avi')]
        for codec, ext in fourcc_candidates:
            if not output_video_path.endswith(ext):
                test_path = output_video_path.rsplit('.', 1)[0] + ext
            else:
                test_path = output_video_path
            
            fourcc = cv2.VideoWriter_fourcc(*codec)
            writer = cv2.VideoWriter(test_path, fourcc, fps, (frame_width, frame_height))
            if writer.isOpened():
                video_writer = writer
                output_video_path = test_path
                print(f"✓ VideoWriter initialisé: {output_video_path}")
                break
            writer.release()
        
        if video_writer is None:
            print("⚠️  Impossible d'initialiser VideoWriter, pas de vidéo de sortie")

    # Traitement
    print("\n[5/5] Début du traitement...")
    print("="*70)
    print("Appuyez sur 'q' pour quitter | 'p' pour pause | 's' pour sauvegarder")
    print("="*70 + "\n")

    frame_id = 0
    paused = False
    
    while cap.isOpened():
        if not paused:
            ret, frame = cap.read()
            if not ret:
                break

            frame_id += 1
            
            # Afficher progression
            if frame_id % 30 == 0:
                progress = (frame_id / total_frames) * 100 if total_frames > 0 else 0
                print(f"Progression: {progress:.1f}% (Frame {frame_id}/{total_frames})", end='\r')

            # Détection
            results = model.infer(frame, confidence=confidence_threshold, iou_threshold=iou_threshold)[0]
            detections = sv.Detections.from_inference(results)

            # Filtrer uniquement les personnes (class 0 dans COCO)
            detections = detections[detections.class_id == 0]

            # Tracking
            detections = byte_tracker.update_with_detections(detections)

            # Mise à jour et statistiques
            stats = dwell_timer.update(detections, frame_id)

            # Créer frame annotée
            annotated_frame = frame.copy()

            # Dessiner les zones
            zone_colors = [(0, 255, 0), (255, 50, 50), (255, 0, 255), (0, 255, 255)]
            for idx, (zone, name) in enumerate(zip(zones, zone_names)):
                color = zone_colors[idx % len(zone_colors)]
                
                # Polygone avec remplissage
                cv2.polylines(annotated_frame, [zone.polygon], isClosed=True, color=color, thickness=4)
                overlay = annotated_frame.copy()
                cv2.fillPoly(overlay, [zone.polygon], color)
                annotated_frame = cv2.addWeighted(annotated_frame, 0.92, overlay, 0.08, 0)
                
                # Label de zone
                centroid = zone.polygon.mean(axis=0).astype(int)
                text = name
                (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.9, 2)
                cv2.rectangle(annotated_frame, (centroid[0]-5, centroid[1]-th-8),
                            (centroid[0]+tw+5, centroid[1]+5), (0, 0, 0), -1)
                cv2.putText(annotated_frame, text, tuple(centroid),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2)

            # Annotations
            annotated_frame = trace_annotator.annotate(annotated_frame, detections)
            annotated_frame = box_annotator.annotate(annotated_frame, detections)

            # Temps d'attente individuel
            for wait_info in stats['current_wait_times']:
                tid = wait_info['tracker_id']
                wait_time = wait_info['wait_time']
                
                bbox_idx = np.where(detections.tracker_id == tid)[0]
                if len(bbox_idx) > 0:
                    bbox = detections.xyxy[bbox_idx[0]]
                    text = f"#{tid}: {wait_time:.1f}s"
                    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
                    
                    x, y = int(bbox[0]), int(bbox[1] - 15)
                    cv2.rectangle(annotated_frame, (x-3, y-th-3), (x+tw+3, y+3), (0, 0, 0), -1)
                    cv2.putText(annotated_frame, text, (x, y),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)

            # Labels avec statut
            labels = []
            for tid in detections.tracker_id:
                if tid in dwell_timer.journeys:
                    status = dwell_timer.journeys[tid].status
                    if status == 'at_checkout':
                        labels.append(f"#{tid} [CAISSE]")
                    elif status == 'in_queue':
                        labels.append(f"#{tid} [FILE]")
                    else:
                        labels.append(f"#{tid}")
                else:
                    labels.append(f"#{tid}")
            
            annotated_frame = label_annotator.annotate(annotated_frame, detections, labels=labels)

            # Statistiques
            annotated_frame = draw_advanced_statistics(annotated_frame, stats)
            
            # Distribution (optionnel)
            if show_distribution and stats['all_wait_times']:
                annotated_frame = draw_wait_time_distribution(
                    annotated_frame, stats['all_wait_times'],
                    (frame_width - 270, 10)
                )
            
            # Écrire la frame dans le fichier vidéo
            if video_writer is not None:
                video_writer.write(annotated_frame)

            # Affichage
            cv2.imshow("Mesure Précise du Temps d'Attente", annotated_frame)
        
        # Contrôles
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            break
        elif key == ord('p'):
            paused = not paused
            print("\n[PAUSE]" if paused else "\n[REPRISE]")
        elif key == ord('s'):
            cv2.imwrite(f"snapshot_frame_{frame_id}.jpg", annotated_frame)
            print(f"\n✓ Snapshot sauvegardé: snapshot_frame_{frame_id}.jpg")

    cap.release()
    
    # Fermer le VideoWriter
    if video_writer is not None:
        video_writer.release()
        print(f"\n✓ Vidéo de sortie sauvegardée: {output_video_path}")
    
    cv2.destroyAllWindows()
    
    # ========== RAPPORT FINAL ==========
    print("\n\n" + "="*70)
    print("RAPPORT FINAL - ANALYSE DU TEMPS D'ATTENTE")
    print("="*70)
    
    stats = dwell_timer._compute_precise_statistics(frame_id)
    
    print(f"\n📊 MÉTRIQUES GLOBALES:")
    print(f"  • Durée vidéo: {frame_id/fps:.2f}s ({frame_id} frames)")
    print(f"  • Personnes uniques détectées: {stats['total_tracked']}")
    print(f"  • Parcours complétés (entrée→caisse): {stats['completed_count']}")
    print(f"  • Taux de complétion: {stats['completion_rate']:.1f}%")
    
    if stats['completed_count'] > 0:
        print(f"\n⏱️  TEMPS D'ATTENTE (sur {stats['completed_count']} parcours complets):")
        print(f"  • MOYENNE: {stats['avg_wait_time']:.2f} secondes")
        print(f"  • Médiane: {stats['median_wait_time']:.2f}s")
        print(f"  • Minimum: {stats['min_wait_time']:.2f}s")
        print(f"  • Maximum: {stats['max_wait_time']:.2f}s")
        print(f"  • Écart-type: {stats['std_wait_time']:.2f}s")
        print(f"\n  • 25% attendent moins de: {stats['percentile_25']:.2f}s")
        print(f"  • 75% attendent moins de: {stats['percentile_75']:.2f}s")
        print(f"  • 90% attendent moins de: {stats['percentile_90']:.2f}s")
    else:
        print(f"\n⚠️  Aucun parcours complet détecté.")
        print(f"   Vérifiez la configuration des zones et la durée de la vidéo.")
    
    print("="*70)
    
    # Sauvegarder les statistiques détaillées
    if output_stats_path:
        final_stats = {
            'video_info': {
                'source': source_video_path,
                'fps': float(fps),
                'total_frames': int(frame_id),
                'duration_seconds': float(frame_id / fps),
                'resolution': f"{frame_width}x{frame_height}"
            },
            'tracking_summary': {
                'total_tracked': int(stats['total_tracked']),
                'completed_journeys': int(stats['completed_count']),
                'completion_rate_percent': float(stats['completion_rate']),
                'people_in_queue': int(stats['queue_count']),
                'people_at_checkout': int(stats['checkout_count'])
            },
            'wait_time_analysis': {
                'average_wait_seconds': float(stats['avg_wait_time']),
                'median_wait_seconds': float(stats['median_wait_time']),
                'std_deviation_seconds': float(stats['std_wait_time']),
                'minimum_wait_seconds': float(stats['min_wait_time']),
                'maximum_wait_seconds': float(stats['max_wait_time']),
                'percentile_25_seconds': float(stats['percentile_25']),
                'percentile_75_seconds': float(stats['percentile_75']),
                'percentile_90_seconds': float(stats['percentile_90'])
            },
            'completed_journeys_details': [
                {
                    'tracker_id': int(j.tracker_id),
                    'entry_frame': int(j.entry_frame),
                    'exit_frame': int(j.exit_frame) if j.exit_frame else None,
                    'entry_time_seconds': float(j.entry_time),
                    'exit_time_seconds': float(j.exit_time) if j.exit_time else None,
                    'total_wait_time_seconds': float(j.total_wait_time) if j.total_wait_time else None,
                    'zones_visited': j.zone_transitions
                }
                for j in dwell_timer.completed_journeys
            ],
            'zones_configuration': [
                {'zone_index': i, 'zone_name': name} 
                for i, name in enumerate(zone_names)
            ],
            'detection_parameters': {
                'model': model_id,
                'confidence_threshold': confidence_threshold,
                'iou_threshold': iou_threshold,
                'entry_confirmation_frames': dwell_timer.entry_confirmation_frames,
                'exit_confirmation_frames': dwell_timer.exit_confirmation_frames
            }
        }
        
        with open(output_stats_path, 'w', encoding='utf-8') as f:
            json.dump(final_stats, f, indent=2, ensure_ascii=False)
        
        print(f"\n✓ Statistiques détaillées sauvegardées: {output_stats_path}")
    
    # Sauvegarder aussi un CSV pour analyse Excel
    if output_stats_path and stats['completed_count'] > 0:
        csv_path = output_stats_path.replace('.json', '.csv')
        try:
            with open(csv_path, 'w', encoding='utf-8') as f:
                f.write("Tracker_ID,Temps_Attente_Secondes,Frame_Entree,Frame_Sortie\n")
                for j in dwell_timer.completed_journeys:
                    f.write(f"{j.tracker_id},{j.total_wait_time:.2f},{j.entry_frame},{j.exit_frame}\n")
            print(f"✓ Données CSV sauvegardées: {csv_path}")
        except Exception as e:
            print(f"⚠️  Erreur lors de la sauvegarde CSV: {e}")
    
    print("\n" + "="*70)
    print("TRAITEMENT TERMINÉ")
    print("="*70 + "\n")

# -------------------- Outil interactif pour définir les zones --------------------
def interactive_zone_selector(video_path: str, output_json: str = "zones.json"):
    """
    Outil interactif pour sélectionner les zones sur la première frame.
    Clic gauche pour ajouter un point, clic droit pour terminer le polygone.
    """
    print("\n" + "="*70)
    print("SÉLECTION INTERACTIVE DES ZONES")
    print("="*70)
    print("\nInstructions:")
    print("  • Clic GAUCHE: Ajouter un point au polygone")
    print("  • Clic DROIT: Terminer le polygone actuel")
    print("  • Touche 'r': Recommencer le polygone actuel")
    print("  • Touche 's': Sauvegarder et passer à la zone suivante")
    print("  • Touche 'q': Quitter et sauvegarder\n")
    
    cap = cv2.VideoCapture(video_path)
    ret, frame = cap.read()
    cap.release()
    
    if not ret:
        print("❌ Impossible de lire la vidéo")
        return
    
    zones = []
    current_points = []
    zone_names = ["File d'attente", "Caisse"]
    current_zone_idx = 0
    
    def mouse_callback(event, x, y, flags, param):
        nonlocal current_points
        
        if event == cv2.EVENT_LBUTTONDOWN:
            current_points.append([x, y])
            print(f"  Point ajouté: ({x}, {y})")
        
        elif event == cv2.EVENT_RBUTTONDOWN:
            if len(current_points) >= 3:
                print(f"✓ Polygone terminé avec {len(current_points)} points")
    
    cv2.namedWindow("Sélection des zones")
    cv2.setMouseCallback("Sélection des zones", mouse_callback)
    
    while current_zone_idx < len(zone_names):
        display_frame = frame.copy()
        
        # Dessiner les zones déjà créées
        for idx, zone_polygon in enumerate(zones):
            color = (0, 255, 0) if idx == 0 else (255, 50, 50)
            cv2.polylines(display_frame, [np.array(zone_polygon, dtype=np.int32)], 
                         True, color, 3)
            cv2.fillPoly(display_frame, [np.array(zone_polygon, dtype=np.int32)], 
                        (*color[:2], color[2], 30))
        
        # Dessiner le polygone en cours
        if len(current_points) > 0:
            for i, point in enumerate(current_points):
                cv2.circle(display_frame, tuple(point), 5, (0, 255, 255), -1)
                if i > 0:
                    cv2.line(display_frame, tuple(current_points[i-1]), 
                            tuple(point), (0, 255, 255), 2)
            
            # Fermer visuellement le polygone
            if len(current_points) > 2:
                cv2.line(display_frame, tuple(current_points[-1]), 
                        tuple(current_points[0]), (0, 255, 255), 2)
        
        # Instructions
        zone_name = zone_names[current_zone_idx]
        cv2.putText(display_frame, f"Zone actuelle: {zone_name}", 
                   (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
        cv2.putText(display_frame, f"Points: {len(current_points)}", 
                   (20, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.putText(display_frame, "Clic gauche: ajouter | Clic droit: terminer | 's': sauver | 'r': reset", 
                   (20, display_frame.shape[0] - 20), cv2.FONT_HERSHEY_SIMPLEX, 
                   0.6, (255, 255, 0), 2)
        
        cv2.imshow("Sélection des zones", display_frame)
        
        key = cv2.waitKey(1) & 0xFF
        
        if key == ord('s') and len(current_points) >= 3:
            zones.append(current_points.copy())
            print(f"✓ Zone '{zone_name}' sauvegardée\n")
            current_points = []
            current_zone_idx += 1
            
        elif key == ord('r'):
            current_points = []
            print("  Polygone réinitialisé\n")
            
        elif key == ord('q'):
            break
    
    cv2.destroyAllWindows()
    
    # Sauvegarder la configuration
    if zones:
        config = {
            "zones": [
                {
                    "name": zone_names[i] if i < len(zone_names) else f"Zone {i+1}",
                    "polygon": zone
                }
                for i, zone in enumerate(zones)
            ]
        }
        
        with open(output_json, 'w') as f:
            json.dump(config, f, indent=2)
        
        print(f"\n✓ Configuration sauvegardée: {output_json}")
        print(f"  {len(zones)} zone(s) créée(s)")
        
        return output_json
    else:
        print("\n⚠️  Aucune zone créée")
        return None

# -------------------- Exemple d'utilisation --------------------
if __name__ == "__main__":
    VIDEO_PATH = "original_videos/Retail.mp4"
    ZONES_CONFIG = "zones.json"
    STATS_OUTPUT = "queue_statistics_precise.json"
    
    print("\n" + "="*70)
    print("SYSTÈME DE MESURE PRÉCISE DU TEMPS D'ATTENTE")
    print("="*70)
    
    # Only create zones.json if it doesn't exist
    if not os.path.exists(ZONES_CONFIG):
        print("\n⚠️  zones.json not found. Creating default configuration...")
        print("   TIP: Run 'python3 create_retail_zones.py' to generate optimized zones")
        zones_config = {
            "zones": [
                {
                    "name": "File d'attente (Zone clients)",
                    "polygon": [[200, 360], [1080, 360], [1080, 720], [200, 720]]
                },
                {
                    "name": "Zone caisse (Sortie)",
                    "polygon": [[0, 0], [1280, 0], [1280, 250], [0, 250]]
                }
            ]
        }
        
        with open(ZONES_CONFIG, "w") as f:
            json.dump(zones_config, f, indent=2)
        
        print(f"✓ Default configuration created: {ZONES_CONFIG}")
    else:
        print(f"\n✓ Using existing zones configuration: {ZONES_CONFIG}")
    
    # Lancer immédiatement le traitement
    print("\n" + "="*70)
    print("DÉMARRAGE DU TRAITEMENT")
    print("="*70)
    print("\n🎬 La vidéo va s'ouvrir avec les annotations en temps réel...")
    print("   Appuyez sur 'q' pour quitter | 'p' pour pause | 's' pour snapshot\n")
    
    main(
        source_video_path=VIDEO_PATH,
        zone_configuration_path=ZONES_CONFIG,
        model_id="yolov8s-640",
        confidence_threshold=0.45,
        iou_threshold=0.45,
        output_stats_path=STATS_OUTPUT,
        output_video_path="results/roboflow_output/output_video.mp4",
        show_distribution=True
    )