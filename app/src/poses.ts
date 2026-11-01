// Poses como rotaciones locales de hueso (radianes). Son la base; el movimiento en reposo se suma encima.
// En el torso y la cabeza, x negativa inclina hacia delante: esta malla mira hacia z negativa.
export type Euler = [number, number, number];

export interface Pose {
  rotations: Record<string, Euler>;
  /** Desplazamientos de huesos IK y de centro, en unidades MMD. */
  positions?: Record<string, Euler>;
  face?: string;
}

const CURL: Record<string, number> = { "１": 0.95, "２": 1.25, "３": 0.9 };

/** Cierra una mano; el modelo del uniforme no tiene dedos y estos huesos se ignoran. */
function fist(side: "左" | "右"): Record<string, Euler> {
  const sign = side === "左" ? -1 : 1;
  const rotations: Record<string, Euler> = {};
  for (const finger of ["人指", "中指", "薬指", "小指"]) {
    for (const [joint, angle] of Object.entries(CURL)) {
      rotations[`${side}${finger}${joint}`] = [0, 0, sign * angle];
    }
  }
  rotations[`${side}親指１`] = [0, sign * 0.5, sign * 0.3];
  rotations[`${side}親指２`] = [0, sign * 0.6, 0];
  return rotations;
}

export const POSES: Record<string, Pose> = {
  // Relajada, como el uniforme de la portada.
  reposo: {
    rotations: {
      左腕: [0, 0, -0.42],
      右腕: [0, 0, 0.42],
      左ひじ: [0, 0.3, 0],
      右ひじ: [0, -0.3, 0],
    },
  },
  // Poses breves mientras responde; siempre mantienen los pies en el suelo.
  feliz: {
    rotations: {
      上半身: [0.02, 0, 0], 頭: [0.03, 0, 0.05],
      左腕: [0, 0.25, -0.55], 右腕: [0, -0.25, 0.55],
      左ひじ: [0, 0.2, 1.1], 右ひじ: [0, -0.2, -1.1],
      ...fist("左"), ...fist("右"),
    },
  },
  timida: {
    rotations: {
      上半身: [-0.05, 0, 0], 首: [-0.05, 0, 0], 頭: [-0.14, 0.08, 0.06],
      左腕: [0, 0.25, -0.62], 右腕: [0, -0.25, 0.62],
      左ひじ: [0, 0.55, 0.15], 右ひじ: [0, -0.55, -0.15],
    },
  },
  decidida: {
    rotations: {
      上半身: [0.03, 0, 0], 頭: [0.02, 0, 0],
      左腕: [0, 0.2, -0.5], 右腕: [0, -0.2, 0.5],
      左ひじ: [0, 0.45, 0.7], 右ひじ: [0, -0.45, -0.7],
      ...fist("左"), ...fist("右"),
    },
  },
  triste: {
    rotations: {
      上半身: [-0.07, 0, 0], 首: [-0.05, 0, 0], 頭: [-0.16, 0, -0.04],
      左腕: [0, 0, -0.56], 右腕: [0, 0, 0.56],
      左ひじ: [0, 0.12, 0], 右ひじ: [0, -0.12, 0],
    },
  },
  sorpresa: {
    rotations: {
      上半身: [0.05, 0, 0], 頭: [0.05, 0, 0],
      左腕: [0, 0.15, -0.2], 右腕: [0, -0.15, 0.2],
      左ひじ: [0, 0.3, 0.75], 右ひじ: [0, -0.3, -0.75],
    },
  },
  pensando: {
    rotations: {
      上半身: [0.01, 0.06, 0], 首: [0, 0.05, 0.02], 頭: [0.05, 0.14, 0.12],
      左腕: [0, 0, -0.42], 右腕: [-0.4, -1.4, 0.4],
      左ひじ: [0, 0.3, 0], 右ひじ: [0, -1.6, -1.94],
    },
  },
  // Inspirada en TOKIMEKI Runners de la portada: puños arriba, rodilla alzada y guiño.
  animada: {
    face: "wink",
    rotations: {
      下半身: [0, 0.12, -0.05],
      上半身: [-0.03, -0.1, 0.07],
      上半身2: [0, -0.05, 0.04],
      首: [0, 0.05, -0.05],
      頭: [0.02, 0.08, -0.1],
      左腕: [0, 0.2, -0.6],
      右腕: [0, -0.2, 0.42],
      左ひじ: [0, 0.3, 2.5],
      右ひじ: [0, -0.3, -2.3],
      左手首: [1.2, 0, 0.1],
      右手首: [1.2, 0, -0.1],
      ...fist("左"),
      ...fist("右"),
    },
    positions: {
      左足ＩＫ: [-0.5, 4.2, 1.2],
      グルーブ: [-0.35, -0.25, 0],
    },
  },
};

/** Pose que acompaña a cada expresión mientras Rina responde. */
export const EXPRESSION_POSES: Record<string, string> = {
  neutral: "reposo",
  nikkorin: "feliz",
  wakuwaku: "feliz",
  teretere: "timida",
  mun: "decidida",
  shun: "triste",
  gaan: "triste",
  bikkuri: "sorpresa",
  thinking: "pensando",
};
