import { useEffect, useRef, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { OrbitControls, Environment, Html } from '@react-three/drei'
import * as THREE from 'three'
import gsap from 'gsap'
import { api, ROOM_W, ROOM_D, GRID, UH, BASE } from './api'
import { useStore } from './store'
import { Equip, RackModel } from './models'

const cam: any = {}
const ZC: any = { A: '#d9e2ef', B: '#e4e9d9', C: '#ecdfd2', D: '#dcd5e8', E: '#d3e6e2' }
const zbox = (z: any) => [z.x * ROOM_W - ROOM_W / 2, z.y * ROOM_D - ROOM_D / 2, (z.x + z.w) * ROOM_W - ROOM_W / 2, (z.y + z.h) * ROOM_D - ROOM_D / 2]
const fp = (r: any, x: number, z: number, rot: number) => { const [w, d] = rot % 180 === 0 ? [r.width, r.depth] : [r.depth, r.width]; return [x - w / 2, z - d / 2, x + w / 2, z + d / 2] }
const snap = (v: number) => Math.round(v / GRID) * GRID
function checkRack(st: any, rack: any, x: number, z: number, rot: number) {
  const zone = st.zones.find((q: any) => { const b = zbox(q); return x >= b[0] && x <= b[2] && z >= b[1] && z <= b[3] })
  if (!zone) return { ok: false, why: 'Outside zones' }
  const [a0, b0, a1, b1] = fp(rack, x, z, rot), zb = zbox(zone)
  if (a0 < zb[0] || b0 < zb[1] || a1 > zb[2] || b1 > zb[3]) return { ok: false, why: 'Crosses zone boundary', zone }
  for (const o of st.racks) if (o.placed && o.id !== rack.id) { const f = fp(o, o.x - ROOM_W / 2, o.z - ROOM_D / 2, o.rotation); if (a0 < f[2] && a1 > f[0] && b0 < f[3] && b1 > f[1]) return { ok: false, why: 'Overlaps ' + o.id, zone } }
  return { ok: true, zone }
}
function flyTo(pos: number[], tgt: number[], d = 1.4) {
  if (!cam.camera) return
  gsap.to(cam.camera.position, { x: pos[0], y: pos[1], z: pos[2], duration: d, ease: 'power2.inOut', onUpdate: () => cam.controls?.update() })
  gsap.to(cam.controls.target, { x: tgt[0], y: tgt[1], z: tgt[2], duration: d, ease: 'power2.inOut' })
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
  const { zones, racks, placements, machines, equipment, mode, inspect, carry, cursor, selPl, ghostU } = st
  const carried = carry && racks.find((r: any) => r.id === carry.id)
  const ghost = carried && cursor ? { x: snap(cursor[0] + ROOM_W / 2) - ROOM_W / 2, z: snap(cursor[1] + ROOM_D / 2) - ROOM_D / 2 } : null
  const gres = ghost ? checkRack(st, carried, ghost.x, ghost.z, carry.rotation) : null
  const place = () => { if (!ghost || !gres?.ok) return st.say(gres?.why || 'Invalid', true); st.run(async () => { await api.post(`/racks/${carry.id}/place`, { x: ghost.x + ROOM_W / 2, z: ghost.z + ROOM_D / 2, rotation: carry.rotation, zone_id: gres.zone.id }); useStore.setState({ carry: null }) }, 'Rack placed & saved') }
  const eqOf = (pl: any) => { const m = machines.find((x: any) => x.id === pl.machine_id); return equipment.find((e: any) => e.id === m?.equipment_id) || { category: 'OTHER', name: m?.name } }
  const ir = inspect && racks.find((r: any) => r.id === inspect)
  const gEq = st.dragEq && ir && ghostU ? { u: Math.min(ghostU, ir.total_u - st.dragEq.u_size + 1) } : null
  return (
    <>
      <ambientLight intensity={0.55} /><directionalLight position={[8, 16, 6]} intensity={1.6} castShadow shadow-mapSize={[2048, 2048]} shadow-camera-left={-14} shadow-camera-right={14} shadow-camera-top={14} shadow-camera-bottom={-14} />
      <Environment preset="warehouse" />
      <mesh rotation-x={-Math.PI / 2} position-y={-0.02} receiveShadow onPointerMove={(e) => carry && useStore.setState({ cursor: [e.point.x, e.point.z] })} onClick={() => carry && place()}><planeGeometry args={[ROOM_W + 2, ROOM_D + 2]} /><meshStandardMaterial color="#9ea4ab" roughness={0.9} /></mesh>
      {zones.map((z: any) => { const b = zbox(z), w = b[2] - b[0], d = b[3] - b[1], cx = (b[0] + b[2]) / 2, cz = (b[1] + b[3]) / 2
        return <group key={z.id}>
          <mesh rotation-x={-Math.PI / 2} position={[cx, 0, cz]} receiveShadow onPointerMove={(e) => { e.stopPropagation(); carry && useStore.setState({ cursor: [e.point.x, e.point.z] }) }} onClick={(e) => { if (carry) { e.stopPropagation(); place() } }}><planeGeometry args={[w - 0.1, d - 0.1]} /><meshStandardMaterial color={ZC[z.id]} roughness={0.55} metalness={0.1} /></mesh>
          {[[cx, b[1], w, 0], [cx, b[3], w, 0], [b[0], cz, d, 1], [b[2], cz, d, 1]].map(([x, zz, l, v]: any, i) => <mesh key={i} position={[x, 0.45, zz]} castShadow><boxGeometry args={v ? [0.12, 0.9, l] : [l, 0.9, 0.12]} /><meshStandardMaterial color="#c9ccd1" roughness={0.8} /></mesh>)}
          <Html position={[cx, 0.02, b[1] + 0.8]} center className="zlabel">ZONE {z.id}</Html>
        </group> })}
      {mode === 'build' && <gridHelper args={[ROOM_W, ROOM_W / GRID, '#2f6bff', '#9fb4d8']} position-y={0.01} />}
      {racks.filter((r: any) => r.placed).map((r: any) => { const [x, z] = rackW(r), insp = inspect === r.id
        return <group key={r.id} position={[x, 0, z]} rotation-y={r.rotation * Math.PI / 180}
          onClick={(e) => { if (carry) return; e.stopPropagation(); if (mode === 'build') useStore.setState({ carry: { id: r.id, rotation: r.rotation } }); else if (!inspect) st.openRack(r.id) }}
          onPointerMove={(e) => { if (carry) { e.stopPropagation(); useStore.setState({ cursor: [e.point.x, e.point.z] }) } }}>
          <RackModel rack={r} inspect={insp} hl={st.highlight === r.id}>
            {placements.filter((p: any) => p.rack_id === r.id).map((p: any) => { const q = eqOf(p); return <group key={p.id} position={[0, BASE + (p.u_position - 1 + p.u_size / 2) * UH, 0]} onClick={(e) => { if (insp) { e.stopPropagation(); useStore.setState({ selPl: p.id }) } }}><Equip cat={q.category} name={q.name} u={p.u_size} sel={selPl === p.id} /></group> })}
            {insp && gEq && <group position={[0, BASE + (gEq.u - 1 + st.dragEq.u_size / 2) * UH, 0]}><Equip cat={st.dragEq.category} name={st.dragEq.name} u={st.dragEq.u_size} ghost bad={!st.freeSlot(r, gEq.u, st.dragEq.u_size)} /></group>}
          </RackModel>
          {(st.highlight === r.id || insp) && <Html position={[0, 2.3, 0]} center className="tag">{r.id}</Html>}
        </group> })}
      {ghost && carried && <mesh position={[ghost.x, 1, ghost.z]} rotation-y={carry.rotation * Math.PI / 180}><boxGeometry args={[carried.width, 2, carried.depth]} /><meshStandardMaterial color={gres?.ok ? '#2f6bff' : '#e5484d'} transparent opacity={0.5} /></mesh>}
      <OrbitControls makeDefault maxPolarAngle={Math.PI / 2.05} enableDamping /><Bridge />
    </>
  )
}
const Stat = ({ k, v }: any) => <div className="stat"><b>{v}</b><span>{k}</span></div>
function Details() {
  const { placements, machines, equipment, persons, selPl, run } = useStore()
  const [chain, setChain] = useState<any>(null); const [u, setU] = useState('')
  const p = placements.find((x: any) => x.id === selPl), m = p && machines.find((x: any) => x.id === p.machine_id)
  useEffect(() => { setChain(null); if (m) api.get(`/machines/${m.id}/power-chain`).then(setChain).catch(() => {}) }, [selPl])
  if (!p || !m) return null
  const eq = equipment.find((e: any) => e.id === m.equipment_id), per = persons.find((x: any) => x.id === m.person_id)
  return <div className="card"><h4>{m.name} <small>{m.id}</small></h4>
    <p>{eq?.manufacturer} {eq?.model} · {p.u_size}U at U{p.u_position} · {eq?.power_w ?? '—'} W<br />Owner: {per?.name || '—'}</p>
    <p className="chain">{chain ? ['socket', 'pdu', 'ups', 'mcb', 'db'].map(k => `${k.toUpperCase()}: ${chain[k] ? (chain[k].id ?? chain[k].number) : '—'}`).join('  →  ') : '…'}</p>
    <div className="row"><input placeholder="Move to U" value={u} onChange={e => setU(e.target.value)} /><button onClick={() => run(() => api.put(`/rack-placements/${p.id}`, { u_position: +u }), 'Moved')}>Move</button>
      <button className="danger" onClick={() => run(async () => { await api.del(`/rack-placements/${p.id}`); useStore.setState({ selPl: null }) }, 'Removed')}>Remove</button></div></div>
}
function Inventory() {
  const { equipment, inspect, racks, placements } = useStore(); const [q, setQ] = useState(''), [cat, setCat] = useState('ALL')
  const r = racks.find((x: any) => x.id === inspect); const used = placements.filter((p: any) => p.rack_id === inspect).reduce((a: number, p: any) => a + p.u_size, 0)
  return <>
    <h3>{r?.id} <small>{used}U used · {r?.total_u - used}U free</small></h3>
    <div className="bar"><i style={{ width: (used / r?.total_u) * 100 + '%' }} /></div>
    <input placeholder="Search equipment" value={q} onChange={e => setQ(e.target.value)} />
    <div className="chips">{['ALL', 'NETWORK', 'COMPUTE', 'STORAGE', 'POWER'].map(c => <button key={c} className={cat === c ? 'on' : ''} onClick={() => setCat(c)}>{c}</button>)}</div>
    <div className="list">{equipment.filter((e: any) => (cat === 'ALL' || e.category === cat) && e.name.toLowerCase().includes(q.toLowerCase())).map((e: any) =>
      <div key={e.id} className="item" draggable onDragStart={() => useStore.setState({ dragEq: e })} onDragEnd={() => useStore.setState({ dragEq: null, ghostU: null })}>
        <b>{e.name}</b><span>{e.u_size}U · {e.category} · {e.power_w} W</span></div>)}</div>
    <p className="hint">Drag an item onto the rack. It snaps to U positions; red means occupied or out of range.</p><Details /></>
}
function Side() {
  const st = useStore(); const [q, setQ] = useState(''), [res, setRes] = useState<any[]>([])
  useEffect(() => { if (!q) return setRes([]); const t = setTimeout(() => api.get('/search/global?q=' + encodeURIComponent(q)).then(setRes).catch(() => {}), 200); return () => clearTimeout(t) }, [q])
  const go = (r: any) => { let id = r.kind === 'racks' ? r.id : null
    if (r.kind === 'machines') id = st.placements.find((p: any) => p.machine_id === r.id)?.rack_id
    const rack = st.racks.find((x: any) => x.id === id)
    if (!rack?.placed) return st.say(rack ? 'Rack not placed on floor' : 'No rack location for ' + r.id, true)
    st.focusRack(id) }
  const s = st.stats
  return <>
    <div className="chips">{['racks', 'search', 'dash'].map(t => <button key={t} className={st.tab === t ? 'on' : ''} onClick={() => useStore.setState({ tab: t })}>{t === 'dash' ? 'Dashboard' : t[0].toUpperCase() + t.slice(1)}</button>)}</div>
    {st.tab === 'racks' && <><button className="primary" onClick={() => st.run(() => api.post('/racks', { id: 'RAC-' + Math.random().toString(36).slice(2, 6).toUpperCase(), name: 'New rack' }), 'Rack created')}>+ New RAC</button>
      <div className="list">{st.zones.map((z: any) => <div key={z.id}><h5>Zone {z.id}</h5>{st.racks.filter((r: any) => r.zone_id === z.id && r.placed).map((r: any) => <div key={r.id} className="item" onClick={() => st.focusRack(r.id)}><b>{r.id}</b></div>)}</div>)}
        <h5>Unplaced</h5>{st.racks.filter((r: any) => !r.placed).map((r: any) => <div key={r.id} className="item" onClick={() => { useStore.setState({ mode: 'build', carry: { id: r.id, rotation: 0 } }); flyTo(...(VIEWS.top as [number[], number[]])) }}><b>{r.id}</b><span>click to place in build mode</span></div>)}</div></>}
    {st.tab === 'search' && <><input placeholder="RAC, machine, person, PDU, UPS, MCB, DB" value={q} onChange={e => setQ(e.target.value)} /><div className="list">{res.map((r, i) => <div key={i} className="item" onClick={() => go(r)}><b>{r.id ?? r.name}</b><span>{r.kind}{r.name ? ' · ' + r.name : ''}</span></div>)}</div></>}
    {st.tab === 'dash' && s && <div className="grid">{[['Zones', s.zones], ['RACs', s.racks], ['Machines', s.machines], ['Installed U', s.installed_u], ['Available U', s.available_u], ['PDUs', s.pdus], ['UPS', s.ups], ['MCBs', s.mcbs], ['DBs', s.dbs]].map(([k, v]: any) => <Stat key={k} k={k} v={v} />)}
      <div className="wide">{Object.entries(s.racks_per_zone).map(([z, n]: any) => <div key={z}>Zone {z}: {n} racks</div>)}</div></div>}
  </>
}
export default function App() {
  const st = useStore(); const wrap = useRef<any>()
  useEffect(() => {
    st.openRack = (id: string) => { const r = useStore.getState().racks.find((x: any) => x.id === id); if (!r) return; const [x, z] = rackW(r), [fx, fz] = front(r)
      useStore.setState({ inspect: id, selPl: null }); flyTo([x + fx * 2.7, 1.0, z + fz * 2.7], [x, 1.0, z], 1.6) }
    st.focusRack = (id: string) => { useStore.setState({ highlight: id, tab: 'racks' }); const r = useStore.getState().racks.find((x: any) => x.id === id); const [x, z] = rackW(r); flyTo([x + 4, 5, z + 5], [x, 0.8, z], 1.2) }
    st.freeSlot = (r: any, u: number, size: number) => u >= 1 && u + size - 1 <= r.total_u && !useStore.getState().placements.some((p: any) => p.rack_id === r.id && u <= p.u_position + p.u_size - 1 && u + size - 1 >= p.u_position)
    st.load()
    const k = (e: KeyboardEvent) => { const s = useStore.getState(); if (e.key === 'r' && s.carry) useStore.setState({ carry: { ...s.carry, rotation: (s.carry.rotation + 90) % 360 } }); if (e.key === 'Escape') useStore.setState({ carry: null }) }
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k)
  }, [])
  const back = () => { useStore.setState({ inspect: null, selPl: null, dragEq: null }); flyTo(...(VIEWS.iso as [number[], number[]]), 1.5) }
  const rack = st.racks.find((r: any) => r.id === st.inspect)
  const onDrag = (e: any) => { if (!st.dragEq || !rack) return; e.preventDefault(); const u = uFromEvent(e, rack); if (u !== st.ghostU) useStore.setState({ ghostU: u }) }
  const onDrop = (e: any) => { e.preventDefault(); const eq = st.dragEq; if (!eq || !rack || !st.ghostU) return; const u = Math.min(st.ghostU, rack.total_u - eq.u_size + 1)
    if (!st.freeSlot(rack, u, eq.u_size)) { st.say(`U${u} (${eq.u_size}U) is occupied or out of range`, true); return useStore.setState({ dragEq: null, ghostU: null }) }
    st.run(async () => { const mid = 'MCH-' + Math.random().toString(36).slice(2, 7).toUpperCase(); await api.post('/machines', { id: mid, name: eq.name, equipment_id: eq.id })
      try { await api.post('/rack-placements', { rack_id: rack.id, machine_id: mid, u_position: u }) } catch (er) { await api.del('/machines/' + mid); throw er } }, `Installed at U${u}`); useStore.setState({ dragEq: null, ghostU: null }) }
  return <div className={'app' + (st.inspect ? ' inspecting' : '')}>
    <div className="stage" ref={wrap} onDragOver={onDrag} onDrop={onDrop}>
      <Canvas shadows camera={{ position: VIEWS.iso[0], fov: 40 }} gl={{ antialias: true }}><World /></Canvas>
      <div className="toolbar">
        <b>IITM Digital Twin</b>
        {!st.inspect ? <>
          <button className={st.mode === 'explore' ? 'on' : ''} onClick={() => useStore.setState({ mode: 'explore', carry: null })}>Explore</button>
          <button className={st.mode === 'build' ? 'on' : ''} onClick={() => useStore.setState({ mode: 'build' })}>Build</button>
          <button onClick={() => flyTo(...(VIEWS.top as [number[], number[]]))}>Top</button><button onClick={() => flyTo(...(VIEWS.iso as [number[], number[]]))}>Isometric</button>
          <button onClick={() => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()}>Fullscreen</button>
          {st.carry && <><button onClick={() => useStore.setState({ carry: { ...st.carry, rotation: (st.carry.rotation + 90) % 360 } })}>Rotate (R)</button>
            <button onClick={() => st.run(() => api.post(`/racks/${st.carry.id}/unplace`), 'Rack unplaced').then(() => useStore.setState({ carry: null }))}>Unplace</button>
            <button className="danger" onClick={() => st.run(async () => { await api.del('/racks/' + st.carry.id); useStore.setState({ carry: null }) }, 'Rack deleted')}>Delete</button></>}
        </> : <button className="primary" onClick={back}>← Back to world</button>}
      </div>
      {st.mode === 'build' && !st.inspect && <div className="hint float">{st.carry ? `Placing ${st.carry.id}: click to drop · R rotate · Esc cancel` : 'Click a rack to pick it up, or pick an unplaced rack from the list.'}</div>}
      {st.loading && <div className="loading">Loading infrastructure…</div>}
      {st.toast && <div className={'toast' + (st.toast.err ? ' err' : '')}>{st.toast.t}</div>}
    </div>
    <aside>{st.inspect ? <Inventory /> : <Side />}</aside>
  </div>
}
