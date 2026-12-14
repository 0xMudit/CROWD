// Draw the three planes from back to front so their translucent edges overlap.
const traces = [
  'M0 94h75l48 27h66', 'M14 177h66l87-49', 'M48 234l85-48h72',
  'M90 271l80-46h42', 'M53 39l94 53h47', 'M158 23l71 40',
  'M356 95h56l80-45h56', 'M370 148h72l65-37h60',
  'M352 202h61l85 48h63', 'M355 171h103l39 22h42', 'M293 62l83-47',
]

const layers = [
  { y: 196, hue: '#ae87ff', face: '#6235d0', side: '#5128a3', dark: '#1d144d' },
  { y: 142, hue: '#70aaff', face: '#295bb9', side: '#1c52ba', dark: '#101f58' },
  { y: 88, hue: '#6ceaff', face: '#177cb9', side: '#087fb7', dark: '#092c63' },
]

export default function StackArt() {
  return <svg className="atlas-art" viewBox="0 0 570 290" aria-hidden="true" fill="none">
    <defs>
      <pattern id="iso-mesh" width="64" height="36" patternUnits="userSpaceOnUse">
        <path d="M0 0 64 36M0 36 64 0" stroke="#71adff" opacity=".16" strokeWidth=".7"/>
      </pattern>
      <radialGradient id="mesh-fade"><stop offset=".44" stopColor="white"/><stop offset="1"/></radialGradient>
      <mask id="mesh-mask"><rect width="570" height="290" fill="url(#mesh-fade)"/></mask>
      <filter id="aura" x="-70%" y="-90%" width="240%" height="280%"><feGaussianBlur stdDeviation="7"/></filter>
      <path id="plane" d="M-114 -6 -12 -62 Q0 -69 12 -62 L114 -6 Q125 0 114 6 L12 62 Q0 69 -12 62 L-114 6 Q-125 0 -114 -6Z"/>
      {layers.map(({hue,face,side,dark}, i) => <g key={i}>
        <linearGradient id={'glass'+i} x1="0" x2=".9" y1="0" y2=".7">
          <stop stopColor={face}/><stop offset=".48" stopColor={dark}/><stop offset="1" stopColor={side}/>
        </linearGradient>
        <linearGradient id={'edge'+i}>
          <stop stopColor={side}/><stop offset=".04" stopColor={hue}/><stop offset=".13" stopColor={side}/>
          <stop offset=".46" stopColor={dark}/><stop offset=".5" stopColor={hue}/><stop offset=".55" stopColor={side}/>
          <stop offset=".82" stopColor={dark}/><stop offset=".98" stopColor={hue}/><stop offset="1" stopColor={side}/>
        </linearGradient>
      </g>)}
    </defs>
    <g mask="url(#mesh-mask)">
      <rect width="570" height="290" fill="url(#iso-mesh)"/>
      {traces.map((d,i) => <g key={d} stroke={i%3 ? '#559dff' : '#ac96ff'}>
        <path d={d} opacity=".65"/>
        <path d={d} strokeWidth="2.4" strokeLinecap="round" strokeDasharray="2 120" className="trace-pulse" style={{animationDelay: -i*0.67+'s'}}/>
      </g>)}
    </g>
    {[[123,121],[80,177],[133,186],[412,95],[442,148],[413,202],[458,171],[147,92]].map(([x,y], i) =>
      <g key={x}><circle cx={x} cy={y} r="7" fill="#4a84fd" opacity=".2"/><circle cx={x} cy={y} r="3" fill={i%3 ? '#78d6ff':'#b19aff'}/></g>)}
    {layers.map(({y,hue,face},i)=><g key={hue} transform={'translate(283 '+y+')'}>
      <use href="#plane" stroke={face} strokeWidth="14" filter="url(#aura)" opacity=".65"/>
      <path d="M-119.5 0V12 Q-119 16 -114 18 L-12 74 Q0 81 12 74 L114 18 Q119 15 119.5 12 V0 L0 56Z"
        fill={'url(#edge'+i+')'} stroke={hue} strokeWidth=".9"/>
      <use href="#plane" fill={'url(#glass'+i+')'} fillOpacity=".93" stroke={hue} strokeWidth="1.8"/>
      <use href="#plane" transform="scale(.89)" stroke={hue} strokeOpacity=".43"/>
      <use href="#plane" transform="scale(.75)" stroke={hue} strokeDasharray="2 4" opacity=".55"/>
      {[0,1,2].map(x=><circle key={x} cx={-93+7*x} cy={24+3.85*x} r="1.55" fill="#fff"/>)}
      {i===2 && <g transform="scale(1 .57) rotate(-29)">
        <path d="M24 -23a34 34 0 1 0 0 46" stroke="white" strokeWidth="13" strokeLinecap="round"/>
        <circle cx="18" r="8" fill="#92ffe3"/>
      </g>}
    </g>)}
  </svg>
}
