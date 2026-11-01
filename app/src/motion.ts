// Movimiento propio de Rina, sin VMD ni Babylon. Cada fotograma calcula desplazamientos por hueso que main.ts suma a la pose.
import type { Euler } from "./poses";

export type MotionState = "idle" | "thinking" | "speaking";
export type GestureName = keyof typeof GESTURES;

export interface MotionFrame {
  rotation: Record<string, Euler>;
  position: Record<string, Euler>;
}

type Bones = Record<string, Euler>;

interface Key {
  at: number;
  rotations: Bones;
  positions: Bones;
}

interface Clip {
  duration: number;
  keys: Key[];
}

interface Active {
  name: GestureName;
  clip: Clip;
  kind: "idle" | "beat" | "main";
  time: number;
  weight: number;
  fading: boolean;
  held: boolean;
}

const key = (at: number, rotations: Bones = {}, positions: Bones = {}): Key => ({ at, rotations, positions });

/** Las claves empiezan y terminan en cero: un gesto siempre sale de la pose base y vuelve a ella. */
function clip(duration: number, keys: Key[]): Clip {
  return { duration, keys: [key(0), ...keys, key(duration)] };
}

function mirrorName(name: string): string {
  return name.replace(/^[左右]/, (side) => (side === "左" ? "右" : "左"));
}

/** Refleja un gesto: el mismo movimiento con el otro lado del cuerpo. */
function mirror(source: Clip): Clip {
  const flipRotations = (bones: Bones): Bones =>
    Object.fromEntries(Object.entries(bones).map(([name, [x, y, z]]) => [mirrorName(name), [x, -y, -z] as Euler]));
  const flipPositions = (bones: Bones): Bones =>
    Object.fromEntries(Object.entries(bones).map(([name, [x, y, z]]) => [mirrorName(name), [-x, y, z] as Euler]));
  return {
    duration: source.duration,
    keys: source.keys.map((item) => key(item.at, flipRotations(item.rotations), flipPositions(item.positions))),
  };
}

/** Los dos brazos a la vez, a partir de lo escrito para el izquierdo. */
function both(bones: Bones): Bones {
  const result: Bones = { ...bones };
  for (const [name, [x, y, z]] of Object.entries(bones)) {
    if (name.startsWith("左")) result[mirrorName(name)] = [x, -y, -z];
  }
  return result;
}

// Se escriben para el lado izquierdo del modelo (x positiva): z positiva en 腕 sube el brazo y en ひじ dobla el antebrazo hacia arriba.
// En el torso y la cabeza, x negativa inclina hacia delante.
const LOOK_ASIDE: Bones = { 頭: [0.03, 0.42, 0.04], 首: [0, 0.2, 0], 上半身: [0, 0.1, 0] };
const TILT: Bones = { 頭: [0.02, 0.05, 0.24], 首: [0, 0, 0.1], 上半身: [0, 0, -0.03] };
const HAND_ON_PHONE: Bones = { 左腕: [0.4, -0.2, 0.72], 左ひじ: [0, 1.3, 2.15], 左手首: [0, 0, 0.1], 頭: [0, 0.04, -0.14], 上半身: [0, 0, -0.03] };
// La mano queda junto a la cabeza y un poco por delante: más afuera se sale de la vista de busto.
const WAVE_ARM = { 左腕: [0.35, -0.15, 0.66] as Euler, 頭: [0, 0.06, -0.08] as Euler };
const waveAt = (bend: number): Bones => ({ ...WAVE_ARM, 左ひじ: [0, 1.1, bend], 左手首: [0, 0, (bend - 2.1) * 0.8] });
const STRETCH: Bones = {
  ...both({ 左腕: [0, 0.1, 1.95], 左ひじ: [0, 0.1, 0.55], 左手首: [0, 0, 0.3] }),
  上半身: [0.06, 0, 0], 上半身2: [0.04, 0, 0], 頭: [0.16, 0, 0],
};
// Van sobre la pose «feliz», que ya dobla el codo: sumar más lo cerraría contra el hombro.
const FISTS_UP: Bones = both({ 左腕: [0, 0.1, 1.15], 左ひじ: [0, 0, 0.8], 左手首: [0, 0, 0.2] });
const FISTS_LOW: Bones = both({ 左腕: [0, 0.1, 0.75], 左ひじ: [0, 0, 0.5], 左手首: [0, 0, 0.1] });

const GESTURES = {
  mirar: clip(3.2, [key(0.7, LOOK_ASIDE), key(2.2, LOOK_ASIDE)]),
  ladear: clip(2.8, [key(0.6, TILT), key(1.9, TILT)]),
  audifono: clip(3.8, [key(0.9, HAND_ON_PHONE), key(1.5, { ...HAND_ON_PHONE, 左手首: [0, 0, 0.3] }), key(2.6, HAND_ON_PHONE)]),
  estirarse: clip(4.6, [key(1, STRETCH, { グルーブ: [0, -0.12, 0] }), key(2.7, { ...STRETCH, 頭: [0.2, 0, 0] }, { グルーブ: [0, -0.06, 0] })]),
  balanceo: clip(5, [
    key(1, { 上半身: [0, 0, 0.06], 頭: [0, 0, -0.1] }, { グルーブ: [0.34, -0.1, 0] }),
    key(2.2, { 上半身: [0, 0, -0.06], 頭: [0, 0, 0.1] }, { グルーブ: [-0.34, -0.1, 0] }),
    key(3.4, { 上半身: [0, 0, 0.06], 頭: [0, 0, -0.1] }, { グルーブ: [0.34, -0.1, 0] }),
  ]),
  saludo: clip(3.2, [
    key(0.55, waveAt(2.3)),
    key(0.85, waveAt(1.85)),
    key(1.15, waveAt(2.3)),
    key(1.45, waveAt(1.85)),
    key(1.75, waveAt(2.3)),
    key(2.2, waveAt(2.15)),
  ]),
  celebrar: clip(2.3, [
    key(0.28, { 上半身: [-0.06, 0, 0], 頭: [-0.06, 0, 0] }, { グルーブ: [0, -0.5, 0] }),
    key(0.7, FISTS_UP, { グルーブ: [0, -0.04, 0] }),
    key(1, FISTS_LOW, { グルーブ: [0, -0.3, 0] }),
    key(1.32, FISTS_UP, { グルーブ: [0, -0.04, 0] }),
  ]),
  sobresalto: clip(1.5, [
    // Va sobre la pose «sorpresa», que ya sube los brazos: aquí manda el respingo del torso.
    key(0.18, { 上半身: [0.08, 0, 0], 頭: [0.08, 0, 0], ...both({ 左腕: [0, 0.08, 0.12], 左ひじ: [0, 0, 0.2] }) }, { グルーブ: [0, -0.1, 0.12] }),
    key(0.7, { 上半身: [0.06, 0, 0], 頭: [0.06, 0, 0], ...both({ 左腕: [0, 0.06, 0.08], 左ひじ: [0, 0, 0.12] }) }, { グルーブ: [0, -0.1, 0.08] }),
  ]),
  timidez: clip(3, [
    key(0.7, { 頭: [-0.1, 0.24, 0.05], 首: [-0.03, 0.08, 0], 上半身: [-0.03, 0, 0] }, { グルーブ: [0.14, -0.05, 0] }),
    key(2, { 頭: [-0.12, 0.18, 0.08], 首: [-0.03, 0.06, 0], 上半身: [-0.03, 0, 0] }, { グルーブ: [-0.1, -0.05, 0] }),
  ]),
  asentir: clip(1.1, [key(0.3, { 頭: [-0.14, 0, 0], 首: [-0.03, 0, 0] }), key(0.55, { 頭: [-0.02, 0, 0] }), key(0.8, { 頭: [-0.08, 0, 0] })]),
  // El antebrazo va hacia delante (y de ひじ), no hacia fuera: abierto hacia el lado parece que señala algo.
  remarcar: clip(1.3, [key(0.38, { 左腕: [0, 0.3, 0.06], 左ひじ: [0, 1, 0.3], 頭: [-0.04, 0, -0.03] }), key(0.72, { 左腕: [0, 0.2, 0.03], 左ひじ: [0, 0.7, 0.18] })]),
  explicar: clip(1.5, [key(0.42, both({ 左腕: [0, 0.3, 0.05], 左ひじ: [0, 0.95, 0.25] })), key(0.88, both({ 左腕: [0, 0.2, 0.02], 左ひじ: [0, 0.6, 0.12] }))]),
} satisfies Record<string, Clip>;

const MIRRORED: Record<string, Clip> = Object.fromEntries(Object.entries(GESTURES).map(([name, source]) => [name, mirror(source)]));

const IDLE_GESTURES: GestureName[] = ["mirar", "ladear", "audifono", "estirarse", "balanceo", "mirar", "ladear"];
const SPEECH_GESTURES: GestureName[] = ["remarcar", "explicar", "remarcar", "asentir"];
const REACTIONS: Record<string, GestureName> = {
  wakuwaku: "celebrar",
  nikkorin: "ladear",
  bikkuri: "sobresalto",
  gaan: "sobresalto",
  teretere: "timidez",
  mun: "asentir",
};
const REACTION_COOLDOWN_S = 15;
const FADE_RATE = 2.5;
const MUTE_RATE = 3;
const FINGERS = ["人指", "中指", "薬指", "小指"];
// Una mano abierta del todo parece señalar. El uniforme no tiene dedos y estos huesos se ignoran.
const RELAXED_CURL: [string, number][] = [["１", 0.22], ["２", 0.38], ["３", 0.28]];
const FINGER_BONES = (["左", "右"] as const).flatMap((side) => FINGERS.flatMap((finger) => RELAXED_CURL.map(([joint, angle]) => ({ name: `${side}${finger}${joint}`, curl: side === "左" ? -angle : angle }))));

/** Todos los huesos que este módulo puede mover; los que un traje no tenga se ignoran. */
export const MOTION_BONES = [...new Set([
  "グルーブ", "下半身", "上半身", "上半身2", "首", "頭", "左肩", "右肩", "左腕", "右腕", "左ひじ", "右ひじ", "左手首", "右手首",
  ...FINGER_BONES.map((finger) => finger.name),
  ...Object.values(GESTURES).flatMap((source) => source.keys.flatMap((item) => [...Object.keys(item.rotations), ...Object.keys(item.positions)])),
].flatMap((name) => [name, mirrorName(name)]))];

/** Muelle críticamente amortiguado: llega al objetivo sin rebotar y sin saltos de velocidad. */
class Spring {
  value = 0;
  private speed = 0;

  constructor(private readonly stiffness: number) {}

  update(target: number, delta: number, stiffness = this.stiffness): number {
    this.speed += (stiffness * stiffness * (target - this.value) - 2 * stiffness * this.speed) * delta;
    this.value += this.speed * delta;
    return this.value;
  }
}

const smooth = (value: number): number => value * value * (3 - 2 * value);

export class Motion {
  private readonly frame: MotionFrame = { rotation: {}, position: {} };
  private readonly active: Active[] = [];
  private readonly lastReaction = new Map<GestureName, number>();
  private time = 0;
  private breathPhase = 0;
  private strength = 1;
  private muted = false;
  private mouthOpen = false;
  private lastGesture: GestureName | null = null;
  private nextGesture: number;
  private nextBeat = 0;
  private nextNod = 0;
  private nextLook = 0;
  private nextShift = 0;
  private lookTarget: Euler = [0, 0, 0];
  private shiftTarget = 0;
  private readonly look = [new Spring(5), new Spring(5), new Spring(5)];
  private readonly shift = new Spring(1.3);
  private readonly lean = new Spring(3);
  private readonly talk = new Spring(4);
  private readonly mouth = new Spring(9);

  constructor(private readonly random: () => number = Math.random) {
    for (const name of MOTION_BONES) {
      this.frame.rotation[name] = [0, 0, 0];
      this.frame.position[name] = [0, 0, 0];
    }
    this.nextGesture = this.between(7, 18);
  }

  gestureNames(): GestureName[] {
    return Object.keys(GESTURES) as GestureName[];
  }

  gestureDuration(name: GestureName): number {
    return GESTURES[name].duration;
  }

  /** Sin gestos en curso solo queda el movimiento lento del reposo. */
  calm(): boolean {
    return this.active.length === 0;
  }

  setMouth(open: boolean): void {
    this.mouthOpen = open;
  }

  /** Mientras suena un VMD lo procedural se apaga poco a poco; los huesos los manda la animación. */
  setMuted(muted: boolean): void {
    this.muted = muted;
    if (muted) this.fade(() => true);
  }

  play(name: GestureName, side: "izquierda" | "derecha" | null = null): void {
    this.fade(() => true);
    this.start(name, "main", side);
  }

  /** Para las pruebas: deja un gesto quieto en un instante, sea cual sea la velocidad de dibujo. Sin nombre, lo suelta. */
  hold(name: GestureName | null, time = 0): void {
    this.fade(() => true);
    if (!name) return;
    this.start(name, "main", "izquierda");
    const item = this.active[this.active.length - 1];
    item.time = time;
    item.held = true;
  }

  /** Un gesto breve al cambiar de cara. Quien escucha no reacciona: «wakuwaku» allí solo es la cara de atender. */
  react(expression: string, listening: boolean): void {
    const name = REACTIONS[expression];
    if (!name || listening || this.muted) return;
    const last = this.lastReaction.get(name);
    if (last !== undefined && this.time - last < REACTION_COOLDOWN_S) return;
    this.lastReaction.set(name, this.time);
    this.play(name);
  }

  update(delta: number, state: MotionState, listening: boolean): MotionFrame {
    this.time += delta;
    this.strength += Math.sign((this.muted ? 0 : 1) - this.strength) * Math.min(delta * MUTE_RATE, Math.abs((this.muted ? 0 : 1) - this.strength));
    for (const name of MOTION_BONES) {
      this.frame.rotation[name].fill(0);
      this.frame.position[name].fill(0);
    }
    this.schedule(state, listening);
    this.breathe(delta, state);
    this.shiftWeight(delta, state);
    this.swayArms(state);
    for (const finger of FINGER_BONES) this.rotate(finger.name, 0, 0, finger.curl);
    this.lookAround(delta, state, listening);
    this.attend(delta, state, listening);
    this.playClips(delta);
    return this.frame;
  }

  private rotate(name: string, x: number, y: number, z: number): void {
    const values = this.frame.rotation[name];
    values[0] += x * this.strength;
    values[1] += y * this.strength;
    values[2] += z * this.strength;
  }

  private move(name: string, x: number, y: number, z: number): void {
    const values = this.frame.position[name];
    values[0] += x * this.strength;
    values[1] += y * this.strength;
    values[2] += z * this.strength;
  }

  private between(low: number, high: number): number {
    return low + this.random() * (high - low);
  }

  /** Suma de senos con periodos sin múltiplos comunes: se mueve sin que se note un ciclo. */
  private drift(seed: number): number {
    return (Math.sin(this.time * 0.43 + seed) + Math.sin(this.time * 0.71 + seed * 2.3) * 0.6 + Math.sin(this.time * 1.13 + seed * 3.7) * 0.3) / 1.9;
  }

  private start(name: GestureName, kind: Active["kind"], side: "izquierda" | "derecha" | null = null): void {
    const flipped = side ? side === "derecha" : this.random() < 0.5;
    // Si otro se está apagando, este entra a su ritmo: sumados a pleno, los brazos pasarían por dentro de la cabeza.
    this.active.push({ name, clip: flipped ? MIRRORED[name] : GESTURES[name], kind, time: 0, weight: this.active.length ? 0 : 1, fading: false, held: false });
  }

  private fade(which: (item: Active) => boolean): void {
    for (const item of this.active) if (which(item)) item.fading = true;
  }

  private busy(): boolean {
    return this.active.some((item) => !item.fading);
  }

  /** Elige el siguiente gesto según lo que esté haciendo; el código decide, nunca el modelo de lenguaje. */
  private schedule(state: MotionState, listening: boolean): void {
    if (this.muted) return;
    if (state !== "idle" || listening) {
      this.fade((item) => item.kind === "idle");
      this.nextGesture = Math.max(this.nextGesture, this.time + this.between(4, 9));
    }
    if (state === "speaking" && this.time >= this.nextBeat) {
      this.nextBeat = this.time + this.between(1.4, 3);
      if (!this.busy()) this.start(SPEECH_GESTURES[Math.floor(this.random() * SPEECH_GESTURES.length)], "beat");
    }
    if (listening && this.time >= this.nextNod) {
      this.nextNod = this.time + this.between(2.5, 5.5);
      if (!this.busy()) this.start("asentir", "beat");
    }
    if (state === "idle" && !listening && this.time >= this.nextGesture) {
      this.nextGesture = this.time + this.between(7, 18);
      if (this.busy()) return;
      const choices = IDLE_GESTURES.filter((name) => name !== this.lastGesture);
      this.lastGesture = choices[Math.floor(this.random() * choices.length)];
      this.start(this.lastGesture, "idle");
    }
  }

  private breathe(delta: number, state: MotionState): void {
    this.breathPhase += delta * (state === "speaking" ? 2.1 : state === "thinking" ? 1.35 : 1.7);
    const breath = Math.sin(this.breathPhase);
    this.rotate("上半身", breath * 0.018, 0, 0);
    this.rotate("上半身2", breath * 0.022, 0, 0);
    this.rotate("左肩", 0, 0, breath * 0.032);
    this.rotate("右肩", 0, 0, -breath * 0.032);
    this.rotate("左腕", 0, 0, -breath * 0.022);
    this.rotate("右腕", 0, 0, breath * 0.022);
    this.move("グルーブ", 0, breath * 0.03, 0);
  }

  /** Apoya el peso en una pierna y luego en la otra. Los pies los fija el IK; la cadera baja para que la rodilla no se estire del todo. */
  private shiftWeight(delta: number, state: MotionState): void {
    if (this.time >= this.nextShift) {
      this.nextShift = this.time + this.between(3.5, 8);
      this.shiftTarget = this.between(-1, 1) * (state === "idle" ? 1 : 0.5);
    }
    const side = this.shift.update(this.shiftTarget, Math.min(delta, 0.05));
    this.move("グルーブ", side * 0.3, -0.1 - Math.abs(side) * 0.08, 0);
    this.rotate("下半身", 0, -this.drift(4.1) * 0.035, side * 0.05);
    this.rotate("上半身", 0, this.drift(4.1) * 0.05, side * 0.05);
    this.rotate("首", 0, 0, -side * 0.02);
  }

  private swayArms(state: MotionState): void {
    const size = state === "thinking" ? 0.5 : 1;
    this.rotate("左腕", this.drift(1.3) * 0.03 * size, this.drift(2.2) * 0.05 * size, this.drift(0.4) * 0.05 * size);
    this.rotate("右腕", this.drift(5.9) * 0.03 * size, this.drift(3.1) * 0.05 * size, this.drift(7.7) * 0.05 * size);
    this.rotate("左ひじ", 0, this.drift(6.3) * 0.07 * size, this.drift(8.1) * 0.04 * size);
    this.rotate("右ひじ", 0, this.drift(9.4) * 0.07 * size, this.drift(2.9) * 0.04 * size);
    this.rotate("左手首", this.drift(3.3) * 0.08 * size, 0, this.drift(1.1) * 0.06 * size);
    this.rotate("右手首", this.drift(4.7) * 0.08 * size, 0, this.drift(6.6) * 0.06 * size);
  }

  /** La mirada salta a un punto, se queda y salta a otro. Al hablar o escuchar vuelve hacia Sebas; al pensar, hacia arriba y más despacio. */
  private lookAround(delta: number, state: MotionState, listening: boolean): void {
    if (this.time >= this.nextLook) {
      if (state === "thinking") {
        this.nextLook = this.time + this.between(2.5, 5);
        this.lookTarget = [this.between(0.04, 0.14), this.between(-0.3, 0.3), this.between(-0.06, 0.06)];
      } else if (state === "speaking" || listening) {
        this.nextLook = this.time + this.between(1.5, 3.5);
        this.lookTarget = [this.between(-0.05, 0.03), this.between(-0.12, 0.12), this.between(-0.05, 0.05)];
      } else {
        this.nextLook = this.time + this.between(2, 6);
        const center = this.random() < 0.3;
        this.lookTarget = center ? [0, 0, 0] : [this.between(-0.1, 0.08), this.between(-0.28, 0.28), this.between(-0.07, 0.07)];
      }
    }
    const stiffness = state === "thinking" ? 2.5 : 5;
    const step = Math.min(delta, 0.05);
    const [pitch, yaw, roll] = this.look.map((spring, axis) => spring.update(this.lookTarget[axis], step, stiffness));
    this.rotate("頭", pitch * 0.7 + this.drift(0.7) * 0.012, yaw * 0.6, roll * 0.8 + this.drift(5.2) * 0.012);
    this.rotate("首", pitch * 0.3, yaw * 0.3, roll * 0.2);
    this.rotate("上半身2", 0, yaw * 0.1, 0);
  }

  /** Inclinarse hacia quien habla y marcar el ritmo de la propia voz. */
  private attend(delta: number, state: MotionState, listening: boolean): void {
    const step = Math.min(delta, 0.05);
    const lean = this.lean.update(listening ? 1 : 0, step);
    this.rotate("上半身", -lean * 0.05, 0, 0);
    this.rotate("頭", -lean * 0.05, 0, lean * 0.07);
    const talk = this.talk.update(state === "speaking" ? 1 : 0, step);
    const mouth = this.mouth.update(this.mouthOpen ? 1 : 0, step);
    const beat = Math.sin(this.time * 3.4);
    this.rotate("頭", beat * 0.032 * talk * (0.4 + mouth * 0.6), 0, 0);
    this.rotate("上半身", Math.sin(this.time * 1.7) * 0.014 * talk, 0, 0);
    this.move("グルーブ", 0, beat * 0.022 * talk, 0);
  }

  private playClips(delta: number): void {
    for (let index = this.active.length - 1; index >= 0; index--) {
      const item = this.active[index];
      if (!item.held) item.time += delta;
      item.weight = Math.min(1, item.weight + delta * (item.fading ? -FADE_RATE : FADE_RATE));
      if (item.time >= item.clip.duration || (item.fading && item.weight <= 0)) {
        this.active.splice(index, 1);
        continue;
      }
      this.sample(item);
    }
  }

  private sample(item: Active): void {
    const keys = item.clip.keys;
    let next = 1;
    while (next < keys.length - 1 && keys[next].at <= item.time) next++;
    const from = keys[next - 1];
    const to = keys[next];
    const amount = smooth(Math.min(1, (item.time - from.at) / Math.max(to.at - from.at, 0.001)));
    const mix = (start: Euler | undefined, end: Euler | undefined, axis: number): number =>
      ((start?.[axis] ?? 0) + ((end?.[axis] ?? 0) - (start?.[axis] ?? 0)) * amount) * item.weight;
    for (const name of new Set([...Object.keys(from.rotations), ...Object.keys(to.rotations)])) {
      this.rotate(name, mix(from.rotations[name], to.rotations[name], 0), mix(from.rotations[name], to.rotations[name], 1), mix(from.rotations[name], to.rotations[name], 2));
    }
    for (const name of new Set([...Object.keys(from.positions), ...Object.keys(to.positions)])) {
      this.move(name, mix(from.positions[name], to.positions[name], 0), mix(from.positions[name], to.positions[name], 1), mix(from.positions[name], to.positions[name], 2));
    }
  }
}
