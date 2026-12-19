"""Offline joint G,Y pixel fit and leave-one-out; never deploys calibration."""
import json,numpy as np
from pathlib import Path
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as Rot
R=Path(__file__).resolve().parents[1];S=Path(__import__('sys').argv[1]).resolve();m=json.loads((S/'session.json').read_text());N=len(m['samples']);data=json.loads((S/f'corners-{N}.json').read_text());D=data['rows']
def vec(T):return np.r_[Rot.from_matrix(T[:3,:3]).as_rotvec(),T[:3,3]]
def mat(v):
 T=np.eye(4);T[:3,:3]=Rot.from_rotvec(v[:3]).as_matrix();T[:3,3]=v[3:];return T
def project(T,obj,k):
 p=np.array(obj)@T[:3,:3].T+T[:3,3];x=p[:,0]/p[:,2];y=p[:,1]/p[:,2];r=x*x+y*y;d=np.zeros(8);d[:len(k['coeffs'])]=k['coeffs'];a,b,c,e,f,g,h,i=d;rad=(1+a*r+b*r*r+f*r**3)/(1+g*r+h*r*r+i*r**3);return np.c_[(x*rad+2*c*x*y+e*(r+2*x*x))*k['fx']+k['ppx'],(y*rad+c*(r+2*y*y)+2*e*x*y)*k['fy']+k['ppy']]
G0=np.array(data['initial_G']);Ys=[np.linalg.inv(r['A'])@G0@np.array(r['B']) for r in D];Y0=Ys[0].copy();Y0[:3,3]=np.mean([y[:3,3] for y in Ys],0);Y0[:3,:3]=Rot.from_matrix([y[:3,:3] for y in Ys]).mean().as_matrix();x0=np.r_[vec(G0),vec(Y0)]
def res(x,indices):
 G,Y=mat(x[:6]),mat(x[6:]);return np.concatenate([(project(np.linalg.inv(G)@np.array(D[i]['A'])@Y,D[i]['obj'],D[i]['k'])-D[i]['img']).ravel() for i in indices])
def fit(indices,start=x0):return least_squares(res,start,args=(indices,),loss='soft_l1',f_scale=.5,max_nfev=200,ftol=1e-10,xtol=1e-10,gtol=1e-8)
def metric(x,i):
 G,Y=mat(x[:6]),mat(x[6:]);d=D[i];pred=np.linalg.inv(G)@np.array(d['A'])@Y;B=np.array(d['B']);e=res(x,[i]).reshape(-1,2);return {'sample':i+1,'corners':len(d['obj']),'single_rms_px':d['single_rms_px'],'joint_rms_px':float(np.sqrt(np.mean(np.sum(e*e,1)))),'board_origin_closure_mm':float(np.linalg.norm(pred[:3,3]-B[:3,3])*1000),'board_rotation_closure_deg':float(Rot.from_matrix(pred[:3,:3].T@B[:3,:3]).magnitude()*180/np.pi)}
r=fit(list(range(N)));
if not r.success:raise RuntimeError(r.message)
G,Y=mat(r.x[:6]),mat(r.x[6:]);out={'status':'candidate_not_deployed','success':bool(r.success),'optimizer_message':r.message,'sample_count':N,'uses_wrist_handeye':False,'fixed_factory_intrinsics':True,'board_config':data['board_config'],'equation':'A @ Y = G @ B','T_base_Gemini_color':G.tolist(),'T_EE_board':Y.tolist(),'views':[metric(r.x,i) for i in range(N)],'global_rms_px':float(np.sqrt(np.mean(np.sum(res(r.x,list(range(N))).reshape(-1,2)**2,1)))),'leave_one_out':[],'projection_crosscheck_max_px':max(float(np.max(abs(project(np.array(d['B']),d['obj'],d['k'])-d['opencv_projection']))) for d in D)}
print('FIT',json.dumps(out),flush=True)
for i in range(N):
 print('PROGRESS',i+1,N,flush=True);h=fit([j for j in range(N) if j!=i],r.x);H=mat(h.x[:6]);v=metric(h.x,i);v.update(fit_success=bool(h.success),camera_origin_shift_mm=float(np.linalg.norm(H[:3,3]-G[:3,3])*1000),camera_rotation_shift_deg=float(Rot.from_matrix(H[:3,:3].T@G[:3,:3]).magnitude()*180/np.pi));out['leave_one_out'].append(v)
rotvecs=np.array([Rot.from_matrix(np.array(D[0]['A'])[:3,:3].T@np.array(d['A'])[:3,:3]).as_rotvec() for d in D[1:]]);out['rotation_excitation_singular_values']=np.linalg.svd(rotvecs,compute_uv=False).tolist();out['tilt_deg']=[d['tilt_deg'] for d in D];out['ee_position_range_mm']=(np.ptp([np.array(d['A'])[:3,3] for d in D],axis=0)*1000).tolist();out['corner_image_bbox_px']=[np.ptp(d['img'],axis=0).tolist() for d in D]
(S/f'joint-fit-{N}.candidate.json').write_text(json.dumps(out,indent=2)+'\n');print('LOO',json.dumps(out['leave_one_out']));print('COVERAGE',out['rotation_excitation_singular_values'],out['tilt_deg'],out['ee_position_range_mm'])
