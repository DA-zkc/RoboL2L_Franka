"""Measured ChArUco board detection; no hardware connections."""
from pathlib import Path
import cv2
import numpy as np
from robol2l_deploy.common.files import read_json, write_json

def make_board(cfg):
    if cfg.get("type") != "charuco":
        raise ValueError("Expected charuco board config")
    x, y = cfg["squares_x"], cfg["squares_y"]
    s, m = cfg["square_length_m"], cfg["marker_length_m"]
    if (type(x) is not int or type(y) is not int or min(x,y)<3 or
            not np.isfinite([s,m]).all() or not .001 <= s <= .1 or not 0 < m < s):
        raise ValueError("Invalid board count or measured dimensions")
    name = cfg["dictionary"]
    if not name.startswith("DICT_") or not hasattr(cv2.aruco,name):
        raise ValueError("Unknown ArUco dictionary")
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco,name))
    if x*y//2 > dictionary.bytesList.shape[0]:
        raise ValueError("Dictionary too small for board")
    board = cv2.aruco.CharucoBoard((x,y),float(s),float(m),dictionary)
    board.setLegacyPattern(cfg.get("legacy_pattern",False))
    return board

def detect_charuco(gray, cfg, K, distortion):
    board = make_board(cfg)
    params = cv2.aruco.CharucoParameters()
    params.cameraMatrix = K
    params.distCoeffs = distortion
    detector = cv2.aruco.CharucoDetector(board,params)
    corners, ids, markers, marker_ids = detector.detectBoard(gray)
    if ids is None or len(ids)<12:
        raise ValueError("Need at least 12 detected ChArUco corners; remove occlusion or improve view")
    if board.checkCharucoCornersCollinear(ids):
        raise ValueError("ChArUco corners are collinear")
    obj, img = board.matchImagePoints(corners,ids)
    return obj, img, {"corner_ids":ids.ravel().tolist(),
                      "marker_ids":[] if marker_ids is None else marker_ids.ravel().tolist()}

def inspect_board(directory, cfg):
    p = Path(directory)
    meta = read_json(p/"observation.json")
    k = meta["intrinsics"]
    if any(abs(v)>1e-12 for v in k["coeffs"]) and k["model"].split(".")[-1] not in ("none","brown_conrady"):
        raise ValueError("Unsupported nonzero distortion model")
    K=np.array([[k["fx"],0,k["ppx"]],[0,k["fy"],k["ppy"]],[0,0,1.]])
    d=np.asarray(k["coeffs"],float)
    image=cv2.imread(str(p/"rgb.png"))
    if image is None: raise ValueError("RGB image missing")
    obj,img,detected=detect_charuco(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),cfg,K,d)
    ok,r,t=cv2.solvePnP(obj,img,K,d)
    if not ok or t[2,0]<=0: raise ValueError("Board pose solve failed")
    projected,_=cv2.projectPoints(obj,r,t,K,d)
    rms=float(np.sqrt(np.mean(np.sum((projected-img)**2,axis=2))))
    T=np.eye(4); T[:3,:3]=cv2.Rodrigues(r)[0];T[:3,3]=t.ravel()
    cv2.aruco.drawDetectedCornersCharuco(image,img,np.array(detected["corner_ids"],np.int32).reshape(-1,1))
    cv2.drawFrameAxes(image,K,d,r,t,.04)
    cv2.imwrite(str(p/"charuco_detection.png"),image)
    result={"board":cfg,**detected,"corner_count":len(img),"reprojection_rms_px":rms,
            "T_camera_board":T.tolist(),"image_geometry_passed":rms<=1,
            "paired_robot_state":meta.get("mode")=="real" and meta.get("robot_state") is not None,
            "note":"One board pose is not hand-eye calibration. Board must remain fixed across samples."}
    write_json(p/"board_detection.json",result)
    return result
