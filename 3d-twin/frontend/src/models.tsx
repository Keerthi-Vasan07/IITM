import { useLayoutEffect, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { Html, Line } from '@react-three/drei'
import { UH, BASE } from './api'
const M = ({ c, m = 0.6, r = 0.4, o = 1, dw = true }: any) => <meshStandardMaterial color={c} metalness={m} roughness={r} transparent={o < 1} opacity={o} depthWrite={dw} />
const Box = ({ p, s, c, m, r, o, dw }: any) => <mesh position={p} castShadow receiveShadow><boxGeometry args={s} /><M c={c} m={m} r={r} o={o} dw={dw} /></mesh>
function Cells({ cols, rows, w, h, z, c, led }: any) {
  const out: any[] = []; const cw = w / cols, ch = h / rows
  for (let i = 0; i < cols; i++) for (let j = 0; j < rows; j++) {
    const x = -w / 2 + cw * (i + 0.5), y = -h / 2 + ch * (j + 0.5)
    out.push(<Box key={i + '_' + j} p={[x, y, z]} s={[cw * 0.82, ch * 0.78, 0.008]} c={c} m={0.2} r={0.7} />)
    if (led) out.push(<mesh key={'l' + i + j} position={[x + cw * 0.3, y + ch * 0.32, z + 0.005]}><boxGeometry args={[0.004, 0.004, 0.003]} /><meshBasicMaterial color={(i + j) % 5 ? '#3ddc84' : '#ffb020'} /></mesh>)
  }
  return <>{out}</>
}
const COL: any = { NETWORK: '#27415f', COMPUTE: '#3b4048', STORAGE: '#2b2e33', POWER: '#55585e', OTHER: '#444' }
export function Equip({ cat, u, name, sel, ghost, bad }: any) {
  const h = u * UH - 0.004, w = 0.48, d = 0.6, f = d / 2 + 0.005
  const col = ghost ? (bad ? '#e5484d' : '#2f6bff') : COL[cat] || COL.OTHER
  const n = (name || '').toLowerCase()
  return (
    <group>
      <mesh castShadow receiveShadow><boxGeometry args={[w, h, d]} /><meshStandardMaterial color={col} metalness={0.7} roughness={0.35} transparent={ghost} opacity={ghost ? 0.55 : 1} emissive={sel ? '#2f6bff' : '#000'} emissiveIntensity={sel ? 0.6 : 0} /></mesh>
      {!ghost && <>
        <Box p={[0, 0, f]} s={[w, h, 0.01]} c="#9aa2ab" m={0.9} r={0.3} />
        <Box p={[-w / 2 - 0.012, 0, f]} s={[0.03, h * 0.9, 0.02]} c="#1b1b1d" />
        <Box p={[w / 2 + 0.012, 0, f]} s={[0.03, h * 0.9, 0.02]} c="#1b1b1d" />
        {cat === 'NETWORK' && (n.includes('patch') ? <Cells cols={12} rows={2} w={w * 0.85} h={h * 0.7} z={f + 0.006} c="#111" /> :
          n.includes('firewall') || n.includes('router') ? <><Cells cols={8} rows={1} w={w * 0.6} h={h * 0.5} z={f + 0.006} c="#111" led /><Box p={[w * 0.33, 0, f + 0.006]} s={[0.07, h * 0.45, 0.006]} c="#0a2a4a" /></> :
          <Cells cols={24} rows={2} w={w * 0.86} h={h * 0.6} z={f + 0.006} c="#0b0b0c" led />)}
        {cat === 'COMPUTE' && <><Cells cols={n.includes('blade') ? 14 : 4} rows={Math.max(1, Math.round(u / (n.includes('blade') ? 1 : 1)))} w={w * 0.7} h={h * 0.8} z={f + 0.006} c="#16181b" led /><Box p={[-w * 0.38, 0, f + 0.006]} s={[0.05, h * 0.6, 0.006]} c="#3ddc84" m={0.1} /></>}
        {cat === 'STORAGE' && <Cells cols={6} rows={Math.max(2, u)} w={w * 0.9} h={h * 0.85} z={f + 0.006} c="#141518" led />}
        {cat === 'POWER' && <><Cells cols={8} rows={1} w={w * 0.7} h={h * 0.5} z={f + 0.006} c="#e8e8e8" /><Box p={[w * 0.38, 0, f + 0.006]} s={[0.05, h * 0.4, 0.006]} c="#0b3d2e" /></>}
        {!['NETWORK', 'COMPUTE', 'STORAGE', 'POWER'].includes(cat) && <Cells cols={6} rows={1} w={w * 0.7} h={h * 0.4} z={f + 0.006} c="#111" />}
      </>}
    </group>
  )
}
export function RackModel({ rack, inspect, children, hl }: any) {
  const h = 2.0, w = rack.width, d = rack.depth, ref = useRef<any>()
  useLayoutEffect(() => {
    const o = new THREE.Object3D()
    for (let i = 0; i < 42; i++) { o.position.set(0, BASE + (i + 0.5) * UH, 0); o.updateMatrix(); ref.current.setMatrixAt(i, o.matrix); ref.current.setColorAt(i, new THREE.Color(i % 3 === 0 ? '#e0e0e0' : '#6b7078')) }
    ref.current.instanceMatrix.needsUpdate = true; if (ref.current.instanceColor) ref.current.instanceColor.needsUpdate = true
  }, [])
  const px = w / 2 - 0.015, pz = d / 2 - 0.015
  return (
    <group>
      {[[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([a, b], i) => <Box key={i} p={[a * px, h / 2, b * pz]} s={[0.03, h, 0.03]} c="#17191c" m={0.8} />)}
      <Box p={[0, h - 0.01, 0]} s={[w, 0.02, d]} c="#202328" /><Box p={[0, 0.04, 0]} s={[w, 0.06, d]} c="#202328" />
      <Box p={[-w / 2 + 0.004, h / 2, 0]} s={[0.008, h, d]} c="#26292e" o={inspect ? 0.05 : 0.28} dw={false} /><Box p={[w / 2 - 0.004, h / 2, 0]} s={[0.008, h, d]} c="#26292e" o={inspect ? 0.05 : 0.28} dw={false} />
      <Box p={[0, h / 2, -d / 2 + 0.004]} s={[w, h, 0.008]} c="#1f2226" />
      {[-1, 1].map(s => <Box key={s} p={[s * 0.255, h / 2, d / 2 - 0.03]} s={[0.02, 1.9, 0.01]} c="#8b9096" m={0.9} />)}
      <instancedMesh ref={ref} args={[undefined as any, undefined as any, 42]} position={[-0.275, 0, d / 2 - 0.022]}><boxGeometry args={[0.012, UH * 0.5, 0.004]} /><meshStandardMaterial /></instancedMesh>
      {children}
      {!inspect && <Box p={[0, h / 2, d / 2 + 0.01]} s={[w - 0.02, h - 0.1, 0.02]} c={hl ? '#2f6bff' : '#0f1114'} m={0.9} r={0.25} o={0.92} />}
      {inspect && Array.from({ length: 42 }, (_, i) => (i + 1) % 2 === 1 || i + 1 === 42 ? <Html key={i} position={[-0.34, BASE + (i + 0.5) * UH, d / 2]} center className="ulabel">{i + 1}</Html> : null)}
    </group>
  )
}

// Real PDU entities are rendered as vertical rack-mounted strips. The source
// workbook does not record outlet count or outlet layout, so no socket count is drawn.
export function PDUModel({ name, position, selected, onClick }: any) {
  return <group position={position} onClick={(e) => { e.stopPropagation(); onClick?.() }}>
    <mesh castShadow receiveShadow><boxGeometry args={[0.075, 1.82, 0.105]} /><meshStandardMaterial color={selected ? '#2f6bff' : '#343a43'} metalness={0.55} roughness={0.42} emissive={selected ? '#163c9a' : '#000'} emissiveIntensity={selected ? 0.25 : 0} /></mesh>
    <mesh position={[0, 0, 0.055]}><boxGeometry args={[0.048, 1.68, 0.006]} /><meshStandardMaterial color="#101820" /></mesh>
    {[-0.7, -0.25, 0.2, 0.65].map((y, i) => <mesh key={i} position={[0.014, y, 0.06]}><sphereGeometry args={[0.006, 8, 8]} /><meshBasicMaterial color={i === 0 ? '#f0b44d' : '#6aa8ff'} /></mesh>)}
    <Html position={[0.13, 0.92, 0]} distanceFactor={8} className="pdu-label">{name}</Html>
  </group>
}

export function AnimatedCable({ points, active = false }: any) {
  const ref = useRef<any>(null)
  useLayoutEffect(() => { if (ref.current?.material) ref.current.material.dashOffset = 0 }, [points])
  // Animated dashes represent the recorded connection only, not electrical flow.
  useFrame((_, delta: number) => {
    if (ref.current?.material) ref.current.material.dashOffset -= delta * (active ? 1.1 : 0.45)
  })
  return <Line ref={ref} points={points} color={active ? '#2f6bff' : '#7894b8'} lineWidth={active ? 2.8 : 1.2}
    dashed dashSize={0.11} gapSize={0.075} transparent opacity={active ? 0.95 : 0.38} />
}
