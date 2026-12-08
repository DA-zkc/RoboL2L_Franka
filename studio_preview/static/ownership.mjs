// A role, operating mode or page lease cannot identify the device token holder.
export function ownershipView(sample, snapshot, livePage, now=Date.now()) {
  const fresh = livePage && snapshot?.owner && sample?.owner===snapshot.owner &&
    now >= sample.at && now-sample.at < 10000 &&
    Number.isFinite(snapshot.sampled) && now/1000-snapshot.sampled>=0 && now/1000-snapshot.sampled<10 &&
    !snapshot.capabilities?.busy && !(snapshot.hand_busy ?? snapshot.experiment?.busy);
  const d=fresh ? sample.data : null;
  if(d?.control_status==="this_session" && d.has_control===true)
    return ["Studio holds control","Desk confirms this Runtime holds control. Closing the last connected Studio tab releases it.","Manage control"];
  if(d?.control_status==="unowned" && d.has_control===false)
    return ["No control holder","Neither Studio nor another Desk session holds control. Choose Acquire control in Manual control, or take control in the open Franka Desk page.","Open control handover"];
  if(d?.control_status==="other_session" && d.has_control===false)
    return ["Another session holds control","Desk reports another holder"+(d.control_owner?" ("+d.control_owner+")":"")+". To transfer to Studio, request control and confirm Grant if Desk asks.","Open control handover"];
  return ["Control unverified","Waiting for a fresh Desk ownership reading. Open Manual control for connection and sign-in details.","Check control status"];
}
