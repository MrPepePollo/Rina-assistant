// Caras del Rina-chan Board. Los valores son nombres de morphs del PMX; null deja la pieza neutral.
export interface Face {
  eyes: string | null;
  mouth: string | null;
}

export const FACES: Record<string, Face> = {
  neutral: { eyes: null, mouth: null },
  nikkorin: { eyes: "笑い", mouth: "ワ" },
  teretere: { eyes: "はぅ", mouth: "口横広げ" },
  mun: { eyes: "なごみ", mouth: "Angry Mouth" },
  shun: { eyes: "涙", mouth: "口角下げ" },
  wakuwaku: { eyes: "びっくり", mouth: "ワ" },
  bikkuri: { eyes: "!?", mouth: "□" },
  gaan: { eyes: "がーん", mouth: "▲" },
  thinking: { eyes: "笑い2", mouth: "D:" },
  wink: { eyes: "ウィンク", mouth: "てへぺろ" },
};

export const BLINK_MORPH = "まばたき";

const EYE_MORPHS = new Set([
  BLINK_MORPH, "はぅ", "笑い", "なごみ", "びっくり", "涙", "Setsunai", "はちゅ目", "Nya", "がーん",
  "Rinablank", "!?", "ウィンク2", "笑い2", "ウィンク", "ウィンク右",
]);
const MOUTH_MORPHS = new Set([
  "あ", "い", "う", "え", "お", "ん", "Angry Mouth", "口横広げ", "ワ", "Rinablank Mouth", "ω",
  "口角下げ", "▲", "□", "てへぺろ", "D:",
]);

export interface MorphTarget {
  setMorphWeight(name: string, weight: number): void;
}

/** Las piezas son discretas: cada grupo muestra un solo morph o el neutral. */
export class BoardController {
  private eyes: string | null = null;
  private mouth: string | null = null;
  private blinking = false;
  private faceMouth: string | null = null;

  constructor(private readonly morph: MorphTarget) {}

  setFace(face: Face): void {
    this.setEyes(face.eyes);
    this.faceMouth = face.mouth;
    this.setMouth(face.mouth);
  }

  /** Durante el habla, null vuelve a la boca de la expresión. */
  setSpeechMouth(name: string | null): void {
    this.setMouth(name ?? this.faceMouth);
  }

  /** Vuelve a aplicar la cara, por ejemplo tras terminar una animación. */
  refresh(): void {
    if (this.eyes) this.morph.setMorphWeight(this.eyes, 1);
    if (this.mouth) this.morph.setMorphWeight(this.mouth, 1);
  }

  setMouth(name: string | null): void {
    if (name !== null && !MOUTH_MORPHS.has(name)) throw new Error(`Boca desconocida: ${name}`);
    if (this.mouth) this.morph.setMorphWeight(this.mouth, 0);
    this.mouth = name;
    if (name) this.morph.setMorphWeight(name, 1);
  }

  /** Parpadea sobre la cara actual sin perderla. */
  setBlink(closed: boolean): void {
    if (closed === this.blinking) return;
    this.blinking = closed;
    if (closed) {
      if (this.eyes) this.morph.setMorphWeight(this.eyes, 0);
      this.morph.setMorphWeight(BLINK_MORPH, 1);
    } else {
      this.morph.setMorphWeight(BLINK_MORPH, 0);
      if (this.eyes) this.morph.setMorphWeight(this.eyes, 1);
    }
  }

  private setEyes(name: string | null): void {
    if (name !== null && !EYE_MORPHS.has(name)) throw new Error(`Ojos desconocidos: ${name}`);
    if (this.eyes && !this.blinking) this.morph.setMorphWeight(this.eyes, 0);
    this.eyes = name;
    if (name && !this.blinking) this.morph.setMorphWeight(name, 1);
  }
}
