// Per-tab history for an explicit local diagnostic download. No camera images are retained.
export class DiagnosticTrace {
  constructor(){this.reset()}
  reset(){this.id=crypto.randomUUID();this.frames=[]}
  add(t,hands,decision){
    this.frames.push({t,hands,decision})
    while(this.frames.length>240 || t-this.frames[0].t>12)this.frames.shift()
  }
}
export const reasons={
  START_POSE_MISMATCH:'Эхлэх байрлал зөрсөн',NO_HAND:'Гар илрээгүй',INVALID_LANDMARKS:'Гар бүрэн харагдахгүй байна',
  LOW_SIMILARITY:'Төстэй байдлын оноо хангалтгүй',AMBIGUOUS_CANDIDATES:'Төстэй үсгүүдийг ялгаж чадсангүй',
  UNSTABLE_POSE:'Гарын байрлалыг тогтворжуулж байна',INSUFFICIENT_FRAMES:'Кадр хангалтгүй',
  INSUFFICIENT_MOTION:'Хөдөлгөөн хангалтгүй',INCOMPLETE_MOTION:'Хөдөлгөөн бүрэн гүйцэд биш байна',
  REVERSED_MOTION:'Хөдөлгөөний чиглэл эсрэг байна',HAND_COUNT_MISMATCH:'Гарын тоо зөрж байна',
  DETECTION_GAP:'Гарын илрүүлэлт тасарсан',NO_VALID_PROTOTYPE:'Тохирох загвар алга',
  DYNAMIC_GESTURE_IN_PROGRESS:'Хөдөлгөөнт дохиог боловсруулж байна',ALREADY_CONFIRMED:'Үсэг аль хэдийн баталгаажсан'
}
