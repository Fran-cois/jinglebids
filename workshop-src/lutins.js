import * as THREE from 'three';

const wool = 0xffe6b2;
const leather = 0x603a30;
const brass = 0xf6b651;
const ink = 0x292a37;
const sage = 0x92c9ac;
const cherry = 0xd55245;
const sphere = new THREE.SphereGeometry(1, 16, 12);
const box = new THREE.BoxGeometry(1, 1, 1);
const tube = new THREE.CylinderGeometry(1, 1, 1, 12);
const cone = new THREE.ConeGeometry(1, 1, 14);
const paint = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.77 });
const up = new THREE.Vector3(0, 1, 0);

// Each independently moving piece shares one draw call across its painted details.
function paintedPiece(parent, build) {
  const positions = [], normals = [], colors = [], indices = [];
  const transform = new THREE.Matrix4();
  const normalTransform = new THREE.Matrix3();
  const vertex = new THREE.Vector3();
  const rotation = new THREE.Quaternion();
  const tint = new THREE.Color();

  function part(geometry, color, position, scale, orientation = [0, 0, 0]) {
    if (orientation.isQuaternion) rotation.copy(orientation);
    else rotation.setFromEuler(new THREE.Euler(...orientation));
    transform.compose(new THREE.Vector3(...position), rotation, new THREE.Vector3(...scale));
    normalTransform.getNormalMatrix(transform);
    tint.set(color);
    const offset = positions.length / 3;
    const verts = geometry.attributes.position, norms = geometry.attributes.normal;
    for (let i = 0; i < verts.count; i++) {
      vertex.fromBufferAttribute(verts, i).applyMatrix4(transform);
      positions.push(vertex.x, vertex.y, vertex.z);
      vertex.fromBufferAttribute(norms, i).applyNormalMatrix(normalTransform);
      normals.push(vertex.x, vertex.y, vertex.z);
      colors.push(tint.r, tint.g, tint.b);
    }
    if (geometry.index) {
      for (const index of geometry.index.array) indices.push(index + offset);
    } else {
      for (let i = 0; i < verts.count; i++) indices.push(i + offset);
    }
  }

  function rod(color, from, to, radius) {
    const a = new THREE.Vector3(...from), b = new THREE.Vector3(...to);
    const delta = b.clone().sub(a);
    const aim = new THREE.Quaternion().setFromUnitVectors(up, delta.clone().normalize());
    part(tube, color, a.lerp(b, 0.5).toArray(), [radius, delta.length(), radius], aim);
  }

  build({
    part, rod,
    oval: (color, pos, dimensions, angles) => part(sphere, color, pos, dimensions, angles),
    block: (color, pos, dimensions, angles) => part(box, color, pos, dimensions, angles),
  });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  geometry.setIndex(indices);
  const mesh = new THREE.Mesh(geometry, paint);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  parent.add(mesh);
  return mesh;
}

function joint(parent, x, y, z) {
  const group = new THREE.Group();
  group.position.set(x, y, z);
  parent.add(group);
  return group;
}

// Rings allow the taper to lean over into the soft hooked tip of a stocking cap.
function knitCap(lean) {
  const rings = [
    [0, 0.115, 0, 0.219, 0.192], [0, 0.185, -0.003, 0.209, 0.182],
    [0.012, 0.281, -0.015, 0.144, 0.132], [0.055, 0.375, -0.021, 0.089, 0.088],
    [0.106, 0.421, -0.018, 0.057, 0.056], [0.16, 0.417, -0.009, 0.032, 0.032],
    [0.184, 0.386, 0.012, 0.006, 0.006],
  ];
  const vertices = [], faces = [];
  const sides = 20;
  for (const [cx, cy, cz, rx, rz] of rings) {
    for (let i = 0; i < sides; i++) {
      const angle = i * Math.PI * 2 / sides;
      vertices.push(cx * lean + rx * Math.cos(angle), cy, cz + rz * Math.sin(angle));
    }
  }
  for (let r = 0; r < rings.length - 1; r++) {
    for (let i = 0; i < sides; i++) {
      const a = r * sides + i, b = r * sides + (i + 1) % sides;
      faces.push(a, a + sides, b, b, a + sides, b + sides);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
  geometry.setIndex(faces);
  geometry.computeVertexNormals();
  return geometry;
}

const caps = [knitCap(-1), knitCap(1)];

function makeTool(g, role) {
  if (role === 'welder') {
    g.rod(ink, [0, -0.038, -0.015], [0, 0.038, 0.102], 0.041);
    g.rod(brass, [0, 0.035, 0.096], [0, 0.102, 0.17], 0.022);
    g.rod(ink, [0, 0.102, 0.17], [0, 0.092, 0.24], 0.024);
    g.oval(0x87e9e9, [0, 0.092, 0.251], [0.015, 0.016, 0.034]);
  } else if (role === 'mechanic') {
    const steel = 0xc3d0c8;
    g.rod(steel, [0, -0.11, -0.038], [0, 0.118, 0.125], 0.026);
    g.rod(leather, [0, -0.085, -0.02], [0, -0.012, 0.031], 0.031);
    g.oval(steel, [0, 0.123, 0.126], [0.065, 0.038, 0.04], [0.64, 0, 0]);
    for (const side of [-1, 1]) {
      g.rod(steel, [side * 0.043, 0.126, 0.129], [side * 0.063, 0.165, 0.165], 0.021);
      g.rod(steel, [side * 0.063, 0.165, 0.165], [side * 0.051, 0.192, 0.187], 0.019);
    }
  } else {
    // The amber handheld meter has a mint readout and a short test lead.
    g.block(ink, [0, 0.055, 0.038], [0.135, 0.191, 0.061], [0.48, 0, 0]);
    g.block(brass, [0, 0.066, 0.04], [0.127, 0.176, 0.064], [0.48, 0, 0]);
    g.block(0x316166, [0, 0.112, 0.018], [0.095, 0.064, 0.012], [0.48, 0, 0]);
    g.rod(0x8af5c3, [-0.031, 0.111, 0.006], [0.028, 0.12, 0.013], 0.005);
    g.rod(ink, [0.038, 0.133, 0.09], [0.05, 0.182, 0.147], 0.011);
    g.oval(cherry, [0.05, 0.185, 0.15], [0.018, 0.018, 0.018]);
  }
}

export function makeLutin({ role, coat, hat, skin }) {
  const welder = role === 'welder', mechanic = role === 'mechanic';
  const group = new THREE.Group();
  group.name = 'Lutin ' + role;
  const skinTone = skin ?? (welder ? 0xb97e58 : mechanic ? 0xf1bf9c : 0xe4a480);
  const jacket = coat ?? (welder ? 0x278c78 : mechanic ? 0xc75140 : 0x497fac);
  const cap = hat ?? (welder ? 0xe97345 : mechanic ? 0xb4343d : 0xe7a447);
  const hair = welder ? 0x59372f : mechanic ? 0xe1ccad : 0x814c31;
  const cuff = welder ? 0xdbab71 : wool;
  const boot = 0x543a34;
  const lean = mechanic ? -1 : 1;
  const salt = welder ? 0.2 : mechanic ? 2.7 : 4.5;

  paintedPiece(group, g => {
    for (const side of [-1, 1]) {
      const x = side * 0.115, z = side * (welder ? 0.045 : 0.028);
      g.oval(0x384950, [x, 0.309, z], [0.077, 0.16, 0.085]);
      g.part(tube, wool, [x, 0.184, z], [0.052, 0.18, 0.053]);
      for (const y of [0.161, 0.215]) g.part(tube, cherry, [x, y, z], [0.054, 0.026, 0.055]);
      g.part(tube, boot, [x, 0.104, z], [0.083, 0.093, 0.084]);
      g.oval(boot, [x + side * 0.013, 0.061, z + 0.05], [0.098, 0.063, 0.147]);
      g.oval(boot, [x + side * 0.043, 0.077, z + 0.144], [0.064, 0.051, 0.089], [-0.42, 0, 0]);
      g.oval(brass, [x + side * 0.046, 0.11, z + 0.206], [0.021, 0.022, 0.021]);
    }
  });

  const torso = joint(group, 0, 0.36, 0);
  paintedPiece(torso, g => {
    g.oval(jacket, [0, 0.24, 0], [0.221, 0.279, 0.168]);
    g.oval(jacket, [0, 0.09, 0.002], [0.223, 0.105, 0.172]);
    if (welder) {
      g.block(leather, [0, 0.259, 0.152], [0.198, 0.248, 0.035], [-0.05, 0, 0]);
      for (const side of [-1, 1]) {
        g.rod(leather, [side * 0.089, 0.35, 0.147], [side * 0.12, 0.445, 0.08], 0.021);
        g.oval(brass, [side * 0.082, 0.359, 0.177], [0.014, 0.014, 0.009]);
      }
    } else {
      for (const y of [0.239, 0.324]) g.oval(brass, [0, y, 0.164], [0.017, 0.016, 0.009]);
      for (const side of [-1, 1]) {
        g.oval(wool, [side * 0.058, 0.416, 0.108], [0.064, 0.036, 0.047], [0, 0, side * 0.34]);
      }
    }
    g.part(tube, leather, [0, 0.138, 0], [0.224, 0.057, 0.176]);
    g.block(brass, [0, 0.139, 0.176], [0.076, 0.053, 0.018]);
    g.block(leather, [0, 0.139, 0.188], [0.044, 0.027, 0.008]);
  });

  const head = joint(torso, 0, 0.674, 0.008);
  const speechAnchor = joint(head, lean * 0.12, 0.46, 0);
  paintedPiece(head, g => {
    g.oval(hair, [0, 0.015, -0.042], [0.216, 0.207, 0.168]);
    for (const side of [-1, 1]) {
      g.part(cone, skinTone, [side * 0.224, -0.001, -0.006], [0.077, 0.176, 0.078], [0, 0, -side * 1.03]);
      g.oval(0xca806a, [side * 0.237, -0.013, 0.046], [0.042, 0.026, 0.019], [0, 0, side * 0.23]);
      g.oval(hair, [side * 0.177, -0.022, 0.066], [0.046, 0.095, 0.057], [0, 0, -side * 0.25]);
      if (!welder && !mechanic) {
        g.oval(hair, [side * 0.17, -0.139, -0.035], [0.059, 0.117, 0.064]);
        g.oval(cap, [side * 0.165, -0.226, -0.027], [0.046, 0.032, 0.052]);
      }
    }
    g.oval(skinTone, [0, 0.005, 0.014], [0.202, 0.207, 0.17]);
    for (const side of [-1, 1]) {
      g.oval(0xe59a80, [side * 0.116, -0.051, 0.147], [0.051, 0.029, 0.019]);
      if (!welder) {
        g.oval(hair, [side * 0.085, 0.055, 0.16], [0.038, 0.012, 0.012], [0, 0, -side * 0.14]);
      }
    }
    g.oval(skinTone, [0, -0.016, 0.189], [0.066, 0.051, 0.069]);
    g.rod(0x874838, [-0.035, -0.088, 0.165], [0, -0.099, 0.169], 0.007);
    g.rod(0x874838, [0, -0.099, 0.169], [0.035, -0.087, 0.165], 0.007);
    if (mechanic) {
      for (const side of [-1, 1]) {
        g.oval(hair, [side * 0.048, -0.059, 0.182], [0.057, 0.025, 0.029], [0, 0, side * 0.16]);
      }
    }
    g.part(caps[lean > 0 ? 1 : 0], cap, [0, 0.006, 0], [1, 1, 1]);
    g.oval(wool, [0, 0.124, 0], [0.229, 0.052, 0.197]);
    g.oval(cap, [0, 0.157, -0.002], [0.217, 0.039, 0.189]);
    for (let i = 0; i < 16; i++) {
      const angle = i * Math.PI / 8;
      g.oval(0xe1c48f, [Math.cos(angle) * 0.222, 0.118, Math.sin(angle) * 0.19],
        [0.008, 0.02, 0.008], [0, angle, -0.28]);
    }
    g.oval(wool, [lean * 0.186, 0.377, 0.012], [0.059, 0.055, 0.056]);
    if (welder) {
      for (const side of [-1, 1]) {
        g.rod(leather, [side * 0.135, 0.035, 0.169], [side * 0.201, 0.063, 0.008], 0.023);
        g.oval(brass, [side * 0.084, 0.031, 0.168], [0.073, 0.056, 0.034]);
        g.oval(0x29484e, [side * 0.084, 0.032, 0.19], [0.055, 0.042, 0.024]);
        g.oval(sage, [side * 0.084 - 0.009, 0.042, 0.21], [0.021, 0.009, 0.005], [0, 0, 0.45]);
      }
      g.rod(brass, [-0.038, 0.038, 0.18], [0.038, 0.038, 0.18], 0.012);
    }
  });
  const eyes = joint(head, 0, 0.006, 0.171);
  if (!welder) paintedPiece(eyes, g => {
    for (const side of [-1, 1]) {
      g.oval(0xfff1d8, [side * 0.082, 0.004, -0.002], [0.033, 0.039, 0.015]);
      g.oval(ink, [side * 0.079 + 0.003, 0, 0.009], [0.019, 0.027, 0.013]);
      g.oval(0xfff3dd, [side * 0.079, 0.008, 0.018], [0.006, 0.007, 0.005]);
    }
  });

  const arms = [-1, 1].map(side => {
    const shoulder = joint(torso, side * 0.157, 0.385, 0.025);
    const elbow = joint(shoulder, side * 0.076, -0.086, 0.196);
    const wrist = joint(elbow, -side * 0.038, 0.074, 0.2);
    paintedPiece(shoulder, g => {
      g.oval(jacket, [side * 0.028, -0.015, 0.035], [0.097, 0.099, 0.1]);
      g.rod(jacket, [side * 0.026, -0.012, 0.034], [side * 0.076, -0.086, 0.196], 0.072);
    });
    paintedPiece(elbow, g => {
      g.oval(jacket, [0, 0, 0], [0.072, 0.072, 0.072]);
      g.rod(jacket, [0, 0, 0], [-side * 0.029, 0.059, 0.164], 0.066);
      g.rod(cuff, [-side * 0.026, 0.053, 0.148], [-side * 0.038, 0.071, 0.193], 0.069);
    });
    paintedPiece(wrist, g => {
      const mitten = welder ? 0x9b6242 : skinTone;
      g.oval(mitten, [0, 0.006, 0.021], [0.065, 0.061, 0.074]);
      g.oval(mitten, [-side * 0.048, 0.023, 0.045], [0.034, 0.032, 0.04]);
      if (side > 0) makeTool(g, role);
      if (side < 0 && !welder && !mechanic) {
        g.rod(ink, [0, -0.024, -0.032], [0, 0.022, 0.112], 0.021);
        g.rod(brass, [0, 0.022, 0.11], [0, 0.042, 0.169], 0.01);
      }
    });
    return { side, shoulder, elbow, wrist };
  });

  function animate(time, phase, progress) {
    const cycle = time * (welder ? 3.2 : mechanic ? 4.6 : 2.3) + salt;
    const stroke = Math.sin(cycle);
    const working = phase === 'repair' ? 1 : 0.4;
    const cheering = phase === 'reboot' ? Math.sin(Math.PI * progress) : 0;
    torso.position.y = 0.36 + 0.011 * Math.cos(cycle) + cheering * Math.abs(stroke) * 0.048;
    torso.rotation.x = 0.11 + 0.042 * stroke * working - 0.21 * cheering;
    torso.rotation.z = 0.029 * Math.sin(cycle * 0.62);
    head.rotation.x = -0.06 + 0.078 * Math.sin(cycle * 0.74) - 0.11 * cheering;
    head.rotation.y = Math.sin(time * 1.18 + salt) * (phase === 'scan' ? 0.26 : 0.113);
    head.rotation.z = 0.044 * Math.cos(cycle * 0.6);
    const blink = Math.max(0, Math.cos(time * 1.6 + salt));
    eyes.scale.y = 1 - 0.9 * Math.pow(blink, 170);
    for (const { side, shoulder, elbow, wrist } of arms) {
      const swing = side > 0 ? stroke : Math.sin(cycle - 0.92);
      shoulder.rotation.x = -0.29 - swing * (mechanic ? 0.19 : 0.094) * working - cheering * 1.65;
      shoulder.rotation.y = -side * (0.12 + 0.058 * Math.cos(cycle) + cheering * 0.26);
      shoulder.rotation.z = -side * cheering * 0.22;
      elbow.rotation.x = -0.05 + swing * 0.07;
      wrist.rotation.z = side > 0 ? (mechanic ? swing * 0.54 : 0.13 * swing) : 0.13;
    }
  }
  const toolTip = welder ? joint(arms[1].wrist, 0, .092, .27) : null;
  animate(0, 'scan', 0);
  return { group, animate, toolTip, speechAnchor };
}
