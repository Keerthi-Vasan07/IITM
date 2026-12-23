import { useEffect, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { OrbitControls, Environment, Html } from '@react-three/drei'
import * as THREE from 'three'
import gsap from 'gsap'
import { api, ROOM_W, ROOM_D, GRID, UH, BASE } from './api'
import { useStore } from './store'
import { Equip, RackModel, PDUModel, AnimatedCable } from './models'

const cam: any = {}
const ZC: any = { A: '#e7edf6', B: '#edf0e8', C: '#f1eae4', D: '#ebe8f2', E: '#e8f0ef' }
const zbox = (z: any) => [z.x * ROOM_W - ROOM_W / 2, z.y * ROOM_D - ROOM_D / 2, (z.x + z.w) * ROOM_W - ROOM_W / 2, (z.y + z.h) * ROOM_D - ROOM_D / 2]
const fp = (r: any, x: number, z: number, rot: number) => { const [w, d] = rot % 180 === 0 ? [r.width, r.depth] : [r.depth, r.width]; return [x - w / 2, z - d / 2, x + w / 2, z + d / 2] }
const snap = (v: number) => Math.round(v / GRID) * GRID
const edgeTargets = (edges: any[], id: string, rel: string) => edges.filter(e => e.source === id && e.relation === rel).map(e => e.target)
const edgeSources = (edges: any[], id: string, rel: string) => edges.filter(e => e.target === id && e.relation === rel).map(e => e.source)
function checkRack(st: any, rack: any, x: number, z: number, rot: number) {
  const zone = st.zones.find((q: any) => { const b = zbox(q); return x >= b[0] && x <= b[2] && z >= b[1] && z <= b[3] })
  if (!zone) return { ok: false, why: 'Outside the conceptual floor zones' }
  const [a0, b0, a1, b1] = fp(rack, x, z, rot), zb = zbox(zone)
  if (a0 < zb[0] || b0 < zb[1] || a1 > zb[2] || b1 > zb[3]) return { ok: false, why: 'Rack crosses a zone boundary', zone }
  for (const o of st.racks) if (o.placed && o.id !== rack.id) { const f = fp(o, o.x - ROOM_W / 2, o.z - ROOM_D / 2, o.rotation); if (a0 < f[2] && a1 > f[0] && b0 < f[3] && b1 > f[1]) return { ok: false, why: 'Overlaps ' + o.id, zone } }
  return { ok: true, zone }
}
let activeTimeline: gsap.core.Timeline | null = null
let activeNavKey: string | null = null

function stopCameraAnimation() {
  if (activeTimeline) {
    activeTimeline.kill()
    activeTimeline = null
  }
  activeNavKey = null
  if (cam.camera) gsap.killTweensOf(cam.camera.position)
  if (cam.controls) gsap.killTweensOf(cam.controls.target)
}

function flyTo(pos: number[], tgt: number[], d = 1.4) {
  if (!cam.camera || !cam.controls) return
  stopCameraAnimation()
  gsap.to(cam.camera.position, { x: pos[0], y: pos[1], z: pos[2], duration: d, ease: 'power2.inOut', onUpdate: () => cam.controls?.update() })
  gsap.to(cam.controls.target, { x: tgt[0], y: tgt[1], z: tgt[2], duration: d, ease: 'power2.inOut' })
}
function flyToMachine(navKey: string, rackPos: number[], rackTarget: number[], machinePos: number[], machineTarget: number[]) {
  if (!cam.camera || !cam.controls) return
  if (activeTimeline?.isActive() && activeNavKey === navKey) return
  stopCameraAnimation()
  activeNavKey = navKey
  const timeline = gsap.timeline({
    onComplete: () => { if (activeTimeline === timeline) { activeTimeline = null; activeNavKey = null } },
    onInterrupt: () => { if (activeTimeline === timeline) { activeTimeline = null; activeNavKey = null } },
  })
  timeline.to(cam.camera.position, { x: rackPos[0], y: rackPos[1], z: rackPos[2], duration: 0.85, ease: 'power2.inOut', onUpdate: () => cam.controls?.update() }, 0)
  timeline.to(cam.controls.target, { x: rackTarget[0], y: rackTarget[1], z: rackTarget[2], duration: 0.85, ease: 'power2.inOut' }, 0)
  timeline.to(cam.camera.position, { x: machinePos[0], y: machinePos[1], z: machinePos[2], duration: 0.95, ease: 'power2.inOut', onUpdate: () => cam.controls?.update() }, 0.7)
  timeline.to(cam.controls.target, { x: machineTarget[0], y: machineTarget[1], z: machineTarget[2], duration: 0.95, ease: 'power2.inOut' }, 0.7)
  activeTimeline = timeline
}
function isRackInView(rack: any): boolean {
  if (!cam.camera || !rack?.placed) return false
  cam.camera.updateMatrixWorld()
  const projScreenMatrix = new THREE.Matrix4().multiplyMatrices(cam.camera.projectionMatrix, cam.camera.matrixWorldInverse)
  const frustum = new THREE.Frustum().setFromProjectionMatrix(projScreenMatrix)
  const [x, z] = rackW(rack)
  return frustum.containsPoint(new THREE.Vector3(x, 1.0, z))
}
const VIEWS: any = { top: [[0, 26, 0.01], [0, 0, 0]], iso: [[13, 15, 17], [0, 0, 0]] }
const rackW = (r: any) => [r.x - ROOM_W / 2, r.z - ROOM_D / 2]
const front = (r: any) => [Math.sin(r.rotation * Math.PI / 180), Math.cos(r.rotation * Math.PI / 180)]
function uFromEvent(e: any, rack: any): number | null {
  if (!cam.camera) return null
  const rc = e.currentTarget.getBoundingClientRect(), v = new THREE.Vector2(((e.clientX - rc.left) / rc.width) * 2 - 1, -((e.clientY - rc.top) / rc.height) * 2 + 1)
  const ray = new THREE.Raycaster(); ray.setFromCamera(v, cam.camera)
  const [fx, fz] = front(rack), [rx, rz] = rackW(rack), pl = new THREE.Plane(new THREE.Vector3(fx, 0, fz), -(rx * fx + rz * fz + rack.depth / 2)), p = new THREE.Vector3()
  if (!ray.ray.intersectPlane(pl, p)) return null
  return Math.floor((p.y - BASE) / UH) + 1
}
function Bridge() { const { camera, controls } = useThree() as any; cam.camera = camera; cam.controls = controls; return null }

function World() {
  const st = useStore()
  const { zones, racks, placements, machines, pdus, edges, mode, inspect, carry, cursor, selectedMachine, selectedEntity } = st
  const carried = carry && racks.find((r: any) => r.id === carry.id)
  const ghost = carried && cursor ? { x: snap(cursor[0] + ROOM_W / 2) - ROOM_W / 2, z: snap(cursor[1] + ROOM_D / 2) - ROOM_D / 2 } : null
  const gres = ghost ? checkRack(st, carried, ghost.x, ghost.z, carry.rotation) : null
  const place = () => { if (!ghost || !gres?.ok) return st.say(gres?.why || 'Invalid position', true); st.run(async () => { await api.post(`/racks/${carry.id}/place`, { x: ghost.x + ROOM_W / 2, z: ghost.z + ROOM_D / 2, rotation: carry.rotation, zone_id: gres.zone.id }); useStore.setState({ carry: null }) }, 'RAC layout position saved') }
  const ir = inspect && racks.find((r: any) => r.id === inspect)
  return <>
    <ambientLight intensity={0.58} /><directionalLight position={[8, 16, 6]} intensity={1.55} castShadow shadow-mapSize={[2048, 2048]} shadow-camera-left={-14} shadow-camera-right={14} shadow-camera-top={14} shadow-camera-bottom={-14} />
    <Environment preset="warehouse" />
    <mesh rotation-x={-Math.PI / 2} position-y={-0.02} receiveShadow onPointerMove={(e) => carry && useStore.setState({ cursor: [e.point.x, e.point.z] })} onClick={() => carry && place()}><planeGeometry args={[ROOM_W + 2, ROOM_D + 2]} /><meshStandardMaterial color="#d9dee6" roughness={0.9} /></mesh>
    {zones.map((z: any) => { const b = zbox(z), w = b[2] - b[0], d = b[3] - b[1], cx = (b[0] + b[2]) / 2, cz = (b[1] + b[3]) / 2
      return <group key={z.id}>
        <mesh rotation-x={-Math.PI / 2} position={[cx, 0, cz]} receiveShadow onPointerMove={(e) => { e.stopPropagation(); carry && useStore.setState({ cursor: [e.point.x, e.point.z] }) }} onClick={(e) => { if (carry) { e.stopPropagation(); place() } }}><planeGeometry args={[w - 0.1, d - 0.1]} /><meshStandardMaterial color={ZC[z.id]} roughness={0.55} metalness={0.1} /></mesh>
        {[[cx, b[1], w, 0], [cx, b[3], w, 0], [b[0], cz, d, 1], [b[2], cz, d, 1]].map(([x, zz, l, v]: any, i: number) => <mesh key={i} position={[x, 0.12, zz]} castShadow><boxGeometry args={v ? [0.025, 0.24, l] : [l, 0.24, 0.025]} /><meshStandardMaterial color="#c9d0da" roughness={0.8} /></mesh>)}
        <Html position={[cx, 0.02, b[1] + 0.8]} center className="zlabel">LAYOUT ZONE {z.id}</Html>
      </group> })}
    {mode === 'build' && <gridHelper args={[ROOM_W, ROOM_W / GRID, '#2f6bff', '#b8c8df']} position-y={0.01} />}
    {racks.filter((r: any) => r.placed).map((r: any) => {
      const [x, z] = rackW(r), insp = inspect === r.id
      const rackPlacements = placements.filter((p: any) => p.rack_id === r.id)
      const rackPdus = pdus.filter((p: any) => edgeTargets(edges, p.id, 'INSTALLED_IN').includes(r.id))
      const pduOffset = (id: string) => (rackPdus.findIndex((p: any) => p.id === id) - (rackPdus.length - 1) / 2) * 0.24
      return <group key={r.id} position={[x, 0, z]} rotation-y={r.rotation * Math.PI / 180}
        onClick={(e) => { if (carry) return; e.stopPropagation(); if (mode === 'build') useStore.setState({ carry: { id: r.id, rotation: r.rotation } }); else if (!inspect) st.openRack(r.id) }}
        onPointerMove={(e) => { if (carry) { e.stopPropagation(); useStore.setState({ cursor: [e.point.x, e.point.z] }) } }}>
        <RackModel rack={r} inspect={insp} hl={st.highlight === r.id}>
          {rackPlacements.map((p: any) => {
            const m = machines.find((q: any) => q.id === p.machine_id)
            if (!m) return null
            const y = BASE + (p.u_position - 1 + p.visual_size / 2) * UH
            return <group key={p.id} position={[0, y, 0]} onClick={(e) => { e.stopPropagation(); st.selectMachine?.(m.id) }}>
              <Equip cat="OTHER" name={m.machine_number} u={p.visual_size} sel={selectedMachine === m.id} />
              <Html position={[0, 0, 0.33]} center distanceFactor={5} className="machine-label">{m.machine_number}</Html>
              {(p.recorded_u_size == null || p.recorded_u_size !== p.visual_size) && <Html position={[0.22, 0.02, 0.32]} distanceFactor={6} className="unknown-u">{p.recorded_u_size == null ? 'U size not recorded' : `Recorded ${p.recorded_u_size}U · positions ${p.visual_size}U`}</Html>}
            </group>
          })}
          {rackPdus.map((pdu: any) => <PDUModel key={pdu.id} name={pdu.pdu_name} position={[r.width / 2 + 0.085, 1.0, pduOffset(pdu.id)]}
            selected={selectedEntity?.id === pdu.id} onClick={() => { useStore.setState({ selectedEntity: { id: pdu.id, type: 'PDU', display: pdu.pdu_name }, selectedMachine: null, highlight: r.id, tab: 'search' }) }} />)}
          {rackPlacements.flatMap((p: any) => {
            const m = machines.find((q: any) => q.id === p.machine_id)
            if (!m) return []
            return edgeTargets(edges, m.id, 'CONNECTED_TO_PDU').filter((pid: string) => rackPdus.some((q: any) => q.id === pid)).map((pid: string) => {
              const y = BASE + (p.u_position - 1 + p.visual_size / 2) * UH
              const endZ = pduOffset(pid), endX = r.width / 2 + 0.085
              const curve = new THREE.CatmullRomCurve3([new THREE.Vector3(0, y, r.depth / 2 + 0.015), new THREE.Vector3(0.18, y, r.depth / 2 + 0.13), new THREE.Vector3(endX * 0.72, 0.95, endZ), new THREE.Vector3(endX, 1.0, endZ)])
              const active = selectedMachine === m.id || selectedEntity?.id === pid
              return <AnimatedCable key={`${m.id}-${pid}`} points={curve.getPoints(24)} active={active} />
            })
          })}
        </RackModel>
        {(st.highlight === r.id || insp) && <Html position={[0, 2.3, 0]} center className="tag">{r.name || r.id}</Html>}
      </group>
    })}
    {ghost && carried && <mesh position={[ghost.x, 1, ghost.z]} rotation-y={carry.rotation * Math.PI / 180}><boxGeometry args={[carried.width, 2, carried.depth]} /><meshStandardMaterial color={gres?.ok ? '#2f6bff' : '#e5484d'} transparent opacity={0.5} /></mesh>}
    <OrbitControls makeDefault maxPolarAngle={Math.PI / 2.05} enableDamping /><Bridge />
  </>
}

function Details({ onOpenManagement }: any) {
  const st = useStore()
  const machine = st.machines.find((m: any) => m.id === st.selectedMachine)
  const personId = machine ? edgeSources(st.edges, machine.id, 'ASSOCIATED_WITH')[0] : null
  const person = st.persons.find((p: any) => p.id === personId)
  const linkedPdus = machine ? edgeTargets(st.edges, machine.id, 'CONNECTED_TO_PDU') : []
  const connectedSockets = linkedPdus.flatMap((pid: string) => edgeTargets(st.edges, pid, 'CONNECTED_TO_SOCKET')).map((sid: string) => st.snapshot?.records?.SOCKET?.find((s: any) => s.id === sid)?.socket_name || sid)
  const [editing, setEditing] = useState(false), [saving, setSaving] = useState(false)
  const [mForm, setMForm] = useState<any>({}), [pForm, setPForm] = useState<any>({})
  useEffect(() => {
    if (!machine) return
    setMForm({ ...machine, connected_pdu_ids: edgeTargets(st.edges, machine.id, 'CONNECTED_TO_PDU') })
    setPForm(person ? { ...person } : {})
    setEditing(false)
  }, [st.selectedMachine, st.snapshot?.data_version])
  if (!machine) return <div className="panel-empty"><h3>Infrastructure details</h3><p>Select a machine in the 3D rack or from search results to inspect its Person, Machine and Power records.</p></div>
  const field = (label: string, key: string, value: any, set: (v: any) => void, disabled = false) => <label className="field"><span>{label}</span><input disabled={!editing || disabled} value={value ?? ''} onChange={e => set(e.target.value)} /></label>
  const save = async () => {
    setSaving(true)
    try {
      const numeric = ['network_port_opened', 'storage_in_tb', 'memory_in_gb', 'cpu_freq_mhz', 'power_watts']
      const machineUpdates: any = {}
      ;['machine_number','machine_name','machine_model','u_model','hostname','ip_address','nodes','network_port_opened','os','storage_in_tb','memory_in_gb','cpu_model','cpu_freq_mhz','gpu_model','gpu_details','power_source','power_watts','asset_status','connected_pdu_ids'].forEach(k => {
        if (mForm[k] !== undefined) machineUpdates[k] = numeric.includes(k) && mForm[k] !== '' ? Number(mForm[k]) : mForm[k]
      })
      const personUpdates: any = {}
      if (person) {
        ['name','department'].forEach(k => { if (pForm[k] !== undefined) personUpdates[k] = pForm[k] })
        if (canEditContacts) ['mobile_no','email','alternate_contact'].forEach(k => { if (pForm[k] !== undefined && pForm[k] !== '[restricted]') personUpdates[k] = pForm[k] })
      }
      await api.updateMachine(machine.id, { machine: machineUpdates, person_id: personId, person: personUpdates })
      await st.load(); setEditing(false); st.say('Machine and associated person changes saved to the Excel source')
    } catch (e: any) { st.say('Save failed: ' + e.message, true) }
    finally { setSaving(false) }
  }
  const restricted = (v: any) => v === '[restricted]'
  const canEditContacts = !!sessionStorage.getItem('iitm_access_token')
  return <div className="details-panel">
    <div className="panel-heading"><div><span className="eyebrow">MACHINE RECORD</span><h3>{machine.machine_number}</h3><small>{machine.id} · {machine.source_sheet || 'RAC not recorded'}</small></div>
      <div className="actions">{!editing && <button onClick={() => st.navigateToMachine?.(machine.id)}>Navigate to Machine</button>}{!editing && <button onClick={() => onOpenManagement?.(machine.id)}>Open record</button>}{editing ? <><button onClick={() => { setMForm({ ...machine, connected_pdu_ids: linkedPdus }); setPForm(person ? { ...person } : {}); setEditing(false) }}>Cancel</button><button className="primary" disabled={saving} onClick={save}>{saving ? 'Saving…' : 'Save changes'}</button></> : <button className="primary" onClick={() => setEditing(true)}>Edit details</button>}</div>
    </div>
    <section><h4>Person details</h4>{person ? <div className="field-grid">
      {field('Person name','name',pForm.name,v=>setPForm((p:any)=>({...p,name:v})))}
      {field('Department','department',pForm.department,v=>setPForm((p:any)=>({...p,department:v})))}
      {field('Mobile number','mobile_no',pForm.mobile_no,v=>setPForm((p:any)=>({...p,mobile_no:v})),restricted(person.mobile_no) || !canEditContacts)}
      {field('Email','email',pForm.email,v=>setPForm((p:any)=>({...p,email:v})),restricted(person.email) || !canEditContacts)}
      {field('Alternate contact','alternate_contact',pForm.alternate_contact,v=>setPForm((p:any)=>({...p,alternate_contact:v})),restricted(person.alternate_contact) || !canEditContacts)}
    </div> : <p className="muted">No associated Person record is present.</p>}
      {person && (!canEditContacts || [person.mobile_no,person.email,person.alternate_contact].some(restricted)) && <p className="hint">Contact fields require the configured contact access token. Add it in the Access tab before viewing or editing them.</p>}
    </section>
    <section><h4>Machine details</h4><div className="field-grid">
      {field('Machine number','machine_number',mForm.machine_number,v=>setMForm((m:any)=>({...m,machine_number:v})))}
      {field('Hostname','hostname',mForm.hostname,v=>setMForm((m:any)=>({...m,hostname:v})))}
      {field('Machine name','machine_name',mForm.machine_name,v=>setMForm((m:any)=>({...m,machine_name:v})))}
      {field('Machine model','machine_model',mForm.machine_model,v=>setMForm((m:any)=>({...m,machine_model:v})))}
      {field('U model','u_model',mForm.u_model,v=>setMForm((m:any)=>({...m,u_model:v})))}
      {field('Machine U size (recorded)', 'u_size', machine.u_size == null ? 'Not recorded' : `${machine.u_size} U`, ()=>{}, true)}
      {field('Rack positions','positions',(machine.positions || []).join(', '),()=>{},true)}
      {field('Operating system','os',mForm.os,v=>setMForm((m:any)=>({...m,os:v})))}
      {field('IP address','ip_address',mForm.ip_address,v=>setMForm((m:any)=>({...m,ip_address:v})))}
      {field('Node information','nodes',mForm.nodes,v=>setMForm((m:any)=>({...m,nodes:v})))}
      {field('CPU model','cpu_model',mForm.cpu_model,v=>setMForm((m:any)=>({...m,cpu_model:v})))}
      {field('CPU frequency (MHz)','cpu_freq_mhz',mForm.cpu_freq_mhz,v=>setMForm((m:any)=>({...m,cpu_freq_mhz:v})))}
      {field('RAM (GB)','memory_in_gb',mForm.memory_in_gb,v=>setMForm((m:any)=>({...m,memory_in_gb:v})))}
      {field('Storage (TB)','storage_in_tb',mForm.storage_in_tb,v=>setMForm((m:any)=>({...m,storage_in_tb:v})))}
      {field('GPU model','gpu_model',mForm.gpu_model,v=>setMForm((m:any)=>({...m,gpu_model:v})))}
      {field('GPU details','gpu_details',mForm.gpu_details,v=>setMForm((m:any)=>({...m,gpu_details:v})))}
      {field('Network port status','network_port_opened',mForm.network_port_opened,v=>setMForm((m:any)=>({...m,network_port_opened:v})))}
      {field('Asset status','asset_status',mForm.asset_status,v=>setMForm((m:any)=>({...m,asset_status:v})))}
    </div></section>
    <section><h4>Power details</h4><div className="field-grid">
      {field('Recorded power rating (W)','power_watts',mForm.power_watts,v=>setMForm((m:any)=>({...m,power_watts:v})))}
      {field('Power source','power_source',mForm.power_source,v=>setMForm((m:any)=>({...m,power_source:v})))}
    </div><div className="pdu-select"><b>Connected PDU records</b>{st.pdus.map((pdu: any) => <label key={pdu.id}><input type="checkbox" disabled={!editing} checked={(mForm.connected_pdu_ids || []).includes(pdu.id)} onChange={e => setMForm((m:any)=>({...m,connected_pdu_ids:e.target.checked ? [...(m.connected_pdu_ids || []),pdu.id].slice(0,2) : (m.connected_pdu_ids || []).filter((id:string)=>id!==pdu.id)}))} /> {pdu.pdu_name}</label>)}</div>
      <p className="hint">PDU supply socket references: {connectedSockets.length ? [...new Set(connectedSockets)].join(', ') : 'Not recorded'}.</p><p className="hint">Power values are recorded/rated values, not measured electricity consumption. The workbook supports up to two recorded PDU branches.</p>
    </section>
  </div>
}

function Side() {
  const st = useStore(); const [q, setQ] = useState('')
  const [accessToken, setAccessToken] = useState(() => sessionStorage.getItem('iitm_access_token') || '')
  const [editToken, setEditToken] = useState(() => sessionStorage.getItem('iitm_edit_token') || '')
  useEffect(() => { const t = setTimeout(() => st.search(q), 180); return () => clearTimeout(t) }, [q])
  const record = st.selectedEntity && st.snapshot?.records?.[st.selectedEntity.type]?.find((r: any) => r.id === st.selectedEntity.id)
  const related = st.selectedEntity ? st.associatedMachines(st.selectedEntity.id, st.selectedEntity.type) : []
  const goEntity = (r: any) => {
    useStore.setState({ selectedEntity: r, selectedMachine: null, tab: 'search' })
    if (r.type === 'MACHINE') st.selectMachineFromSearch?.(r.id)
    else if (r.type === 'RAC') st.focusRack?.(r.id)
    else if (r.type === 'PDU') {
      const rackId = edgeTargets(st.edges, r.id, 'INSTALLED_IN')[0]
      if (rackId) st.focusRack?.(rackId)
    }
  }
  const countFor = (rackId: string) => st.placements.filter((p: any) => p.rack_id === rackId).length
  return <>
    <div className="side-tabs"><button className={st.tab === 'racks' ? 'on' : ''} onClick={() => useStore.setState({ tab: 'racks' })}>RACs</button><button className={st.tab === 'search' ? 'on' : ''} onClick={() => useStore.setState({ tab: 'search' })}>Search</button><button className={st.tab === 'dash' ? 'on' : ''} onClick={() => useStore.setState({ tab: 'dash' })}>Overview</button><button className={st.tab === 'settings' ? 'on' : ''} onClick={() => useStore.setState({ tab: 'settings' })}>Access</button></div>
    {st.tab === 'racks' && <>
      <div className="section-title"><div><h3>Rack layout</h3><p>Place RACs to configure the conceptual floor view.</p></div><button onClick={() => { useStore.setState({ cameraRackId: null }); flyTo(...(VIEWS.top as [number[], number[]])) }}>Top view</button></div>
      {st.zones.map((z: any) => <div key={z.id} className="zone-list"><h5>Layout zone {z.id}</h5>{st.racks.filter((r: any) => r.zone_id === z.id && r.placed).map((r: any) => <div key={r.id} className="item" onClick={() => st.focusRack?.(r.id)}><b>{r.name || r.id}</b><span>{countFor(r.id)} machines placed from recorded rack positions</span></div>)}</div>)}
      <h5>Unplaced RACs</h5>{st.racks.filter((r: any) => !r.placed).map((r: any) => <div key={r.id} className="item" onClick={() => { useStore.setState({ mode: 'build', carry: { id: r.id, rotation: 0 }, cameraRackId: null }); flyTo(...(VIEWS.top as [number[], number[]])) }}><b>{r.name || r.id}</b><span>Set a floor-layout position</span></div>)}
      <p className="hint">Actual room coordinates are not present in the source workbook. Floor positions are configurable layout metadata, not verified physical locations. PDU strips appear on the rack's right side as a visual convention; the source does not record left/right mounting sides.</p>
    </>}
    {st.tab === 'search' && <>
      <h3>Infrastructure search</h3><p className="muted">Search people, machines, hostnames, IPs, RACs, PDUs and electrical entities.</p>
      <input placeholder="Search any infrastructure record…" value={q} onChange={e => setQ(e.target.value)} />
      <div className="list">{st.searchResults.map((r: any) => <div key={r.id} className={'item ' + (st.selectedEntity?.id === r.id ? 'selected' : '')} onClick={() => goEntity(r)}><b>{r.display}</b><span>{r.type} · {r.id} · {r.match_type}</span></div>)}</div>
      {st.selectedEntity && <div className="entity-summary"><span className="eyebrow">SELECTED {st.selectedEntity.type}</span><h3>{record?.machine_number || record?.name || record?.rac_name || record?.pdu_name || record?.ups_name || record?.mcb_name || record?.db_name || st.selectedEntity.display}</h3><small>{st.selectedEntity.id}</small>
        {record && <div className="record-pairs">{Object.entries(record).filter(([k,v]) => k !== 'id' && v !== '' && v !== null && !Array.isArray(v)).slice(0,10).map(([k,v]) => <div key={k}><span>{k.replace(/_/g,' ')}</span><b>{String(v)}</b></div>)}</div>}
        <h4>Associated machines ({related.length})</h4>{related.map((m: any) => <div key={m.id} className="item" onClick={() => st.selectMachineFromSearch?.(m.id)}><b>{m.machine_number}</b><span>{m.machine_name} · {m.source_sheet || 'RAC not recorded'}</span></div>)}
        {!related.length && <p className="hint">No associated machine records were found through the recorded relationships.</p>}
      </div>}
    </>}
    {st.tab === 'dash' && <>
      <h3>Infrastructure overview</h3><p className="muted">Live totals from the central infrastructure dataset.</p>
      <div className="grid">{Object.entries(st.snapshot?.counts || {}).filter(([k]) => k !== 'POWER').map(([k,v]: any) => <div className="stat" key={k}><b>{v}</b><span>{k}</span></div>)}</div>
      <div className="card"><b>Rack capacity</b>{st.racks.map((r: any) => <p key={r.id}>{r.name}: {r.total_u}U total · {r.used_u ?? 'Not recorded'}U stored used</p>)}</div>
      <p className="hint">Calculated values and exclusions are available in Infrastructure Management.</p>
      <button className="primary wide-button" onClick={() => useStore.setState({ page: 'management' })}>Open Infrastructure Management</button>
    </>}
    {st.tab === 'settings' && <>
      <h3>Access settings</h3><p className="muted">Tokens are kept in this browser session and sent only to the local IITM application.</p>
      <label className="field">Contact access token<input type="password" value={accessToken} onChange={e => setAccessToken(e.target.value)} placeholder="IITM_ACCESS_TOKEN" /></label>
      <label className="field">Edit token<input type="password" value={editToken} onChange={e => setEditToken(e.target.value)} placeholder="IITM_EDIT_TOKEN (if configured)" /></label>
      <button className="primary wide-button" onClick={() => { accessToken ? sessionStorage.setItem('iitm_access_token', accessToken) : sessionStorage.removeItem('iitm_access_token'); editToken ? sessionStorage.setItem('iitm_edit_token', editToken) : sessionStorage.removeItem('iitm_edit_token'); st.load(); st.say('Access settings applied to this session') }}>Save access settings</button>
      <button className="wide-button" onClick={() => { setAccessToken(''); setEditToken(''); sessionStorage.removeItem('iitm_access_token'); sessionStorage.removeItem('iitm_edit_token'); st.load() }}>Clear tokens</button>
      <p className="hint">Contact fields remain masked unless the configured contact access token is valid. Editing is protected by IITM_EDIT_TOKEN when the server administrator sets it.</p>
    </>}
  </>
}

function QuickQueries() {
  const [presets, setPresets] = useState<any[]>([]), [selected, setSelected] = useState<any>(null), [result, setResult] = useState<any>(null), [busy, setBusy] = useState(false)
  const [q, setQ] = useState('')
  useEffect(() => { api.presets().then(setPresets).catch(() => setPresets([])) }, [])
  const run = async (item: any) => { setSelected(item); setBusy(true); setResult(null); try { setResult(await api.executeQuery(item.spec)) } catch (e: any) { setResult({ error: e.message }) } finally { setBusy(false) } }
  const visible = presets.filter(p => (p.title + ' ' + p.description).toLowerCase().includes(q.toLowerCase()))
  return <div className="quick-page"><div className="quick-head"><div><span className="eyebrow">GUIDED MANAGEMENT</span><h2>What would you like to know?</h2><p>Run a ready-made infrastructure question without building a query.</p></div><button onClick={() => useStore.setState({ page: 'management' })}>Advanced management →</button></div>
    <input className="quick-search" placeholder="Filter questions…" value={q} onChange={e => setQ(e.target.value)} />
    <div className="quick-layout"><div className="quick-list">{visible.map(p => <button key={p.id} className={selected?.id === p.id ? 'quick-item active' : 'quick-item'} onClick={() => run(p)}><b>{p.title}</b><span>{p.category} · {p.description}</span></button>)}</div>
      <div className="quick-result"><h3>{selected?.title || 'Query results'}</h3>{busy ? <p>Running query…</p> : result ? result.error ? <div className="error-note">{result.error}</div> : <>
        <p className="muted">Status: {result.status} · {result.page?.total_rows ?? result.rows?.length ?? 0} result rows</p>
        {result.rows?.length ? <div className="table-wrap"><table><thead><tr>{(result.columns || []).map((c: any) => <th key={c.key}>{c.label}</th>)}</tr></thead><tbody>{result.rows.slice(0,100).map((row: any, i: number) => <tr key={i}>{(result.columns || []).map((c: any) => { const v = row[c.key]; return <td key={c.key}>{Array.isArray(v) ? v.join(', ') : v && typeof v === 'object' ? JSON.stringify(v) : v == null ? '—' : String(v)}</td> })}</tr>)}</tbody></table></div> : <p className="muted">No records matched this question.</p>}
        <details className="audit-details"><summary>Calculation scope and audit details</summary><pre>{JSON.stringify({ scope: result.scope, calculations: result.calculations, warnings: result.warnings }, null, 2)}</pre></details>
      </> : <p className="muted">Choose a question to see its results. All calculations use the existing deterministic query engine.</p>}</div></div>
  </div>
}

function MachinePage({ onOpenManagement }: any) {
  const st = useStore()
  useEffect(() => {
    st.openRack = (id: string) => { const r = useStore.getState().racks.find((x: any) => x.id === id); if (!r?.placed) return; const [x, z] = rackW(r), [fx, fz] = front(r); useStore.setState({ inspect: id, highlight: id, cameraRackId: id, selectedMachine: null }); flyTo([x + fx * 2.7, 1.0, z + fz * 2.7], [x, 1.0, z], 1.6) }
    st.focusRack = (id: string) => { const r = useStore.getState().racks.find((x: any) => x.id === id); if (!r) return; if (!r.placed) return st.say('This RAC has no configured floor-layout position yet.', true); useStore.setState({ highlight: id, inspect: id, cameraRackId: id, selectedMachine: null }); const [x,z] = rackW(r); flyTo([x+4,5,z+5],[x,0.8,z],1.2) }
    st.selectMachine = (id: string) => {
      const s = useStore.getState(), p = s.placements.find((x: any) => x.machine_id === id), m = s.machines.find((x: any) => x.id === id)
      if (!m) return st.say('Machine record was not found in the central dataset.', true)
      if (!p) { useStore.setState({ selectedMachine: id, selectedEntity: null }); return st.say('No valid recorded rack position exists. Machine details are available without a 3D location.', true) }
      const r = s.racks.find((x: any) => x.id === p.rack_id)
      useStore.setState({ inspect: r?.id || s.inspect, highlight: r?.id || s.highlight, selectedMachine: id, selectedEntity: null })
    }
    st.navigateToMachine = (id: string) => {
      const s = useStore.getState(), p = s.placements.find((x: any) => x.machine_id === id), m = s.machines.find((x: any) => x.id === id)
      if (!m) return st.say('Machine record was not found in the central dataset.', true)
      if (!p) { useStore.setState({ selectedMachine: id, selectedEntity: null }); return st.say('No valid recorded rack position exists. Machine details are available without a 3D location.', true) }
      const r = s.racks.find((x: any) => x.id === p.rack_id)
      useStore.setState({ inspect: r?.id || null, highlight: r?.id || null, selectedMachine: id, selectedEntity: null })
      if (!r?.placed) return st.say(`${r?.name || p.rack_id} has not been positioned on the floor layout. Details are available; camera navigation requires a floor position.`, true)
      useStore.setState({ cameraRackId: r.id })
      const [x,z] = rackW(r), [fx,fz] = front(r), y = BASE + (p.u_position - 1 + p.visual_size/2) * UH
      flyToMachine(`machine:${id}:${r.id}`, [x+fx*5,3.2,z+fz*5],[x,1.0,z],[x+fx*2.6,Math.max(0.75,y+0.35),z+fz*2.6],[x,y,z])
    }
    st.selectMachineFromSearch = (id: string) => {
      const s = useStore.getState(), p = s.placements.find((x: any) => x.machine_id === id), m = s.machines.find((x: any) => x.id === id)
      if (!m) return st.say('Machine record was not found in the central dataset.', true)
      if (!p) { useStore.setState({ selectedMachine: id, selectedEntity: null }); return st.say('No valid recorded rack position exists. Machine details are available without a 3D location.', true) }
      const r = s.racks.find((x: any) => x.id === p.rack_id)
      useStore.setState({ inspect: r?.id || null, highlight: r?.id || null, selectedMachine: id, selectedEntity: null, tab: 'search' })
      if (!r?.placed) return st.say(`${r?.name || p.rack_id} has not been positioned on the floor layout. Details are available; camera navigation requires a floor position.`, true)
      if (s.cameraRackId === r.id && isRackInView(r)) return
      useStore.setState({ cameraRackId: r.id })
      const [x,z] = rackW(r), [fx,fz] = front(r), y = BASE + (p.u_position - 1 + p.visual_size/2) * UH
      flyToMachine(`machine:${id}:${r.id}`, [x+fx*5,3.2,z+fz*5],[x,1.0,z],[x+fx*2.6,Math.max(0.75,y+0.35),z+fz*2.6],[x,y,z])
    }
    st.focusMachine = st.navigateToMachine
    st.load().then(() => {
      const entityId = new URLSearchParams(window.location.search).get('entity')
      if (!entityId) return
      const s = useStore.getState(), records = s.snapshot?.records || {}
      const type = Object.keys(records).find((k: string) => (records[k] || []).some((r: any) => r.id === entityId))
      if (!type) return st.say(`Record ${entityId} was not found in the current infrastructure dataset.`, true)
      const rec = records[type].find((r: any) => r.id === entityId)
      const display = rec.machine_number || rec.name || rec.rac_name || rec.pdu_name || rec.socket_name || rec.ups_name || rec.mcb_name || rec.db_name || entityId
      useStore.setState({ selectedEntity: { id: entityId, type, display }, tab: 'search' })
      if (type === 'MACHINE') s.selectMachineFromSearch(entityId)
      else if (type === 'RAC') s.focusRack(entityId)
      else if (type === 'PDU') { const rackId = edgeTargets(s.edges, entityId, 'INSTALLED_IN')[0]; if (rackId) s.focusRack(rackId) }
    })
    return () => stopCameraAnimation()
  }, [])
  const back = () => { useStore.setState({ inspect: null, cameraRackId: null, selectedMachine: null, selectedEntity: null, selPl: null, carry: null }); flyTo(...(VIEWS.iso as [number[], number[]]), 1.5) }
  const rack = st.racks.find((x: any) => x.id === st.inspect)
  const onDrag = (e: any) => { if (!st.dragEq || !rack) return; e.preventDefault(); const u = uFromEvent(e, rack); if (u !== st.ghostU) useStore.setState({ ghostU: u }) }
  const onDrop = (e: any) => { e.preventDefault(); st.say('Inventory records are edited in the machine details panel. Drag-installing sample equipment is disabled to protect the Excel source data.', true); useStore.setState({ dragEq: null, ghostU: null }) }
  return <div className={'app' + (st.inspect ? ' inspecting' : '')}>
    <div className="stage" onDragOver={onDrag} onDrop={onDrop}>
      <Canvas shadows camera={{ position: VIEWS.iso[0], fov: 40 }} gl={{ antialias: true }}><World /></Canvas>
      <div className="toolbar">
        <b>IITM Infrastructure Intelligence</b>
        {!st.inspect ? <><button className={st.mode === 'explore' ? 'on' : ''} onClick={() => useStore.setState({ mode: 'explore', carry: null })}>Explore</button><button className={st.mode === 'build' ? 'on' : ''} onClick={() => useStore.setState({ mode: 'build' })}>Configure floor</button><button onClick={() => { useStore.setState({ cameraRackId: null }); flyTo(...(VIEWS.top as [number[], number[]])) }}>Top</button><button onClick={() => { useStore.setState({ cameraRackId: null }); flyTo(...(VIEWS.iso as [number[], number[]])) }}>Isometric</button><button onClick={() => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()}>Fullscreen</button>
          {st.carry && <><button onClick={() => useStore.setState({ carry: { ...st.carry, rotation: (st.carry.rotation + 90) % 360 } })}>Rotate (R)</button><button onClick={() => st.run(() => api.post(`/racks/${st.carry.id}/unplace`), 'RAC unplaced').then(() => useStore.setState({ carry: null }))}>Unplace</button></>}
        </> : <button className="primary" onClick={back}>← Full infrastructure view</button>}
      </div>
      {st.mode === 'build' && !st.inspect && <div className="hint float">{st.carry ? `Positioning ${st.carry.id}: click to place · R rotate · Esc cancel` : 'Select an unplaced RAC from the right panel, then click the floor to set its layout position.'}</div>}
      {st.loading && <div className="loading">Loading central infrastructure data…</div>}
      {st.toast && <div className={'toast' + (st.toast.err ? ' err' : '')}>{st.toast.t}</div>}
    </div>
    <aside>{st.selectedMachine ? <Details onOpenManagement={onOpenManagement} /> : <Side />}</aside>
  </div>
}

export default function App() {
  const st = useStore()
  const [managementEntity, setManagementEntity] = useState('')
  useEffect(() => { const key = (e: KeyboardEvent) => { const s = useStore.getState(); if (e.key.toLowerCase() === 'r' && s.carry) useStore.setState({ carry: { ...s.carry, rotation: (s.carry.rotation + 90) % 360 } }); if (e.key === 'Escape') useStore.setState({ carry: null }) }; window.addEventListener('keydown', key); return () => window.removeEventListener('keydown', key) }, [])
  return <div className="app-shell">
    <header className="app-header"><div className="brand-mark">I</div><div className="brand-copy"><b>IITM Infrastructure Intelligence</b><span>Infrastructure management · 3D digital twin</span></div>
      <nav><button className={st.page === 'twin' ? 'active' : ''} onClick={() => useStore.setState({ page: 'twin' })}>3D Digital Twin</button><button className={st.page === 'quick' ? 'active' : ''} onClick={() => useStore.setState({ page: 'quick' })}>Guided Queries</button><button className={st.page === 'management' ? 'active' : ''} onClick={() => { setManagementEntity(''); useStore.setState({ page: 'management' }) }}>Infrastructure Management</button></nav>
    </header>
    {st.page === 'twin' && <MachinePage onOpenManagement={(id: string) => { setManagementEntity(id); useStore.setState({ page: 'management' }) }} />}
    {st.page === 'quick' && <QuickQueries />}
    {st.page === 'management' && <div className="management-frame"><iframe title="IITM Infrastructure Management" src={managementEntity ? `/management/?entity=${encodeURIComponent(managementEntity)}` : "/management/"} /></div>}
  </div>
}
