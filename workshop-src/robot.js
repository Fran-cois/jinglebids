import * as THREE from 'three';

// Keep one flat span across each face and spend the remaining segments on its fillets.
function roundedCase(width, height, depth, radius) {
  const segments = 5;
  const geometry = new THREE.BoxGeometry(2, 2, 2, segments, segments, segments);
  const { position, normal } = geometry.attributes;
  const point = new THREE.Vector3();
  const direction = new THREE.Vector3();
  const core = new THREE.Vector3();
  const half = [width / 2, height / 2, depth / 2];
  for (let i = 0; i < position.count; i++) {
    point.fromBufferAttribute(position, i);
    for (let axis = 0; axis < 3; axis++) {
      const n = point.getComponent(axis);
      core.setComponent(axis, THREE.MathUtils.clamp(n * segments, -1, 1) * (half[axis] - radius));
      direction.setComponent(axis, Math.sign(n) * Math.max(0, Math.abs(n) - 1 / segments));
    }
    direction.normalize();
    core.addScaledVector(direction, radius);
    position.setXYZ(i, core.x, core.y, core.z);
    normal.setXYZ(i, direction.x, direction.y, direction.z);
  }
  return geometry;
}

// The marks on the glass share a single mesh per expression.
function facePixels(eyes, mouth, material, blink = false) {
  const vertices = [];
  const colors = [];
  const pitch = 0.025;
  const mint = new THREE.Color('#aaffca');
  const peach = new THREE.Color('#ff9f74');
  function draw(rows, x, y, color) {
    rows.forEach((row, j) => [...row].forEach((value, i) => {
      if (value !== '#') return;
      const a = x + (i - row.length / 2) * pitch;
      const b = y - j * pitch;
      const size = pitch * .96;
      vertices.push(a, b, 0, a, b - size, 0, a + size, b, 0,
        a + size, b, 0, a, b - size, 0, a + size, b - size, 0);
      for (let k = 0; k < 6; k++) colors.push(color.r, color.g, color.b);
    }));
  }
  draw(blink ? ['####'] : eyes[0], -.146, blink ? .025 : .075, mint);
  draw(blink ? ['####'] : eyes[1], .146, blink ? .025 : .075, eyes[2] ? peach : mint);
  draw(mouth, 0, -.048, mint);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  return new THREE.Mesh(geometry, material);
}

export function makeRobot() {
  const group = new THREE.Group();
  group.name = 'Bench agent';
  const frame = new THREE.Group();
  group.add(frame);
  frame.rotation.y = .32;

  const paint = (color, roughness = .48, metalness = .04) =>
    new THREE.MeshStandardMaterial({ color, roughness, metalness });
  const shell = paint('#ffe5a7', .37);
  const ivory = paint('#fff5d6', .32);
  const accent = paint('#cd613e', .4);
  const enamel = paint('#35565a');
  const rubber = paint('#263e43', .82);
  const glass = paint('#152d34', .27);
  const brass = paint('#d7a05b', .35, .39);
  const pcb = paint('#347666');
  const wire = paint('#f4b65d');
  const diode = new THREE.MeshBasicMaterial({ color: '#b5ffbd' });
  const ball = new THREE.SphereGeometry(1, 16, 12);
  const cylinder = new THREE.CylinderGeometry(1, 1, 1, 20);
  function add(parent, geometry, material, x, y, z) {
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(x, y, z);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    parent.add(mesh);
    return mesh;
  }
  function box(parent, mat, x, y, z, w, h, d, r) {
    return add(parent, roundedCase(w, h, d, r), mat, x, y, z);
  }
  function joint(parent, mat, x, y, z, radius) {
    const mesh = add(parent, ball, mat, x, y, z);
    mesh.scale.setScalar(radius);
    return mesh;
  }
  function pin(parent, mat, x, y, z, r, length, axis = 'y') {
    const mesh = add(parent, cylinder, mat, x, y, z);
    mesh.scale.set(r, length, r);
    if (axis === 'x') mesh.rotation.z = Math.PI / 2;
    if (axis === 'z') mesh.rotation.x = Math.PI / 2;
    return mesh;
  }
  function pivot(parent, x, y, z) {
    const part = new THREE.Group();
    part.position.set(x, y, z);
    parent.add(part);
    return part;
  }

  for (const sign of [-1, 1]) {
    box(frame, rubber, sign * .186, .047, .029, .242, .094, .335, .043);
    box(frame, accent, sign * .186, .097, .054, .239, .11, .33, .05);
    pin(frame, brass, sign * .186, .16, -.01, .068, .14);
  }

  const body = pivot(frame, 0, .19, 0);
  box(body, enamel, 0, .134, -.012, .604, .328, .397, .071);
  box(body, shell, 0, .145, .014, .61, .294, .391, .056);
  pin(body, rubber, 0, .306, 0, .143, .095);
  pin(body, brass, 0, .35, 0, .153, .038);

  // The drop-down cover reveals a circuit cartridge and its three contact pads.
  box(body, rubber, 0, .148, .206, .38, .188, .041, .018);
  box(body, pcb, 0, .148, .231, .325, .145, .017, .008);
  for (const x of [-.091, -.015, .062]) {
    box(body, brass, x, .147, .244, .035, .082, .016, .006);
  }
  box(body, diode, .114, .178, .246, .018, .023, .009, .004);
  const hatch = pivot(body, 0, .036, .233);
  box(hatch, accent, 0, .101, .014, .395, .205, .043, .02);
  box(hatch, brass, 0, .162, .039, .124, .019, .01, .004);
  for (const x of [-.132, .132]) pin(body, brass, x, .035, .249, .023, .067, 'x');

  const arms = [-1, 1].map(sign => {
    const arm = pivot(body, sign * .32, .195, 0);
    joint(arm, brass, 0, 0, 0, .084);
    box(arm, accent, sign * .049, -.08, .01, .122, .192, .142, .052);
    joint(arm, rubber, sign * .073, -.17, .01, .054);
    box(arm, ivory, sign * .078, -.211, .046, .119, .117, .139, .04);
    for (const claw of [-1, 1]) {
      const finger = box(arm, brass, sign * .08 + claw * .038, -.263, .075, .033, .071, .048, .014);
      finger.rotation.z = -claw * .21;
    }
    return arm;
  });

  const head = pivot(body, 0, .353, 0);
  box(head, accent, 0, .254, -.06, .859, .499, .415, .078);
  box(head, shell, 0, .258, .039, .885, .511, .415, .086);
  box(head, ivory, 0, .251, .192, .834, .456, .151, .07);
  box(head, enamel, 0, .252, .261, .72, .351, .072, .034);
  box(head, glass, 0, .252, .293, .658, .296, .042, .02);
  for (const sign of [-1, 1]) {
    pin(head, enamel, sign * .439, .259, -.018, .136, .068, 'x');
    pin(head, accent, sign * .474, .259, -.018, .097, .044, 'x');
    pin(head, brass, sign * .5, .259, -.018, .046, .018, 'x');
    for (const y of [.107, .381]) pin(head, brass, sign * .375, y, .259, .016, .018, 'z');
  }

  const aerial = pivot(head, -.228, .49, -.047);
  pin(aerial, enamel, 0, .026, 0, .076, .075);
  pin(aerial, brass, 0, .137, 0, .017, .186);
  joint(aerial, accent, 0, .241, 0, .059);
  pin(head, enamel, .225, .504, .013, .073, .032);
  pin(head, wire, .225, .524, .013, .058, .026);

  const pixels = new THREE.MeshBasicMaterial({ vertexColors: true, toneMapped: false });
  const eye = ['.##.', '####', '####', '.##.'];
  const cross = ['#..#', '.##.', '.##.', '#..#'];
  const happy = ['.##.', '#..#', '#..#'];
  const faces = [
    { eyes: [eye, cross, true], mouth: ['..##', '##..'] },
    { eyes: [eye, eye], mouth: ['.##.', '#..#', '.##.'] },
    { eyes: [happy, happy], mouth: ['#...#', '.###.'] },
  ].map(({ eyes, mouth }) => [false, true].map(blink => {
    const face = facePixels(eyes, mouth, pixels, blink);
    face.position.set(0, .257, .316);
    head.add(face);
    return face;
  }));
  const accents = ['#d66941', '#409b94', '#d9993d'];
  let lastVariant = -1;
  function animate(time, phase, progress, variant = 0) {
    const mode = phase === 'reboot' ? 2 : phase === 'repair' ? 1 : 0;
    const p = THREE.MathUtils.clamp(progress, 0, 1);
    if (variant !== lastVariant) {
      accent.color.set(accents[variant % accents.length] ?? accents[0]);
      lastVariant = variant;
    }
    const beat = Math.sin(time * 3.5);
    const wobble = mode === 0 ? Math.pow(Math.max(Math.sin(time * 3.2), 0), 16) : 0;
    const cheer = mode === 2 ? Math.sin(Math.PI * p) : 0;
    body.position.y = .19 + .007 * beat + cheer * .027 * (1 + Math.cos(time * 7));
    head.rotation.z = -.04 + wobble * .092 + cheer * .08 * beat;
    head.rotation.y = .03 * Math.sin(time * 1.65) - .08 * wobble;
    aerial.rotation.z = .18 + wobble * .17 + .063 * Math.sin(time * 4.2);
    const open = mode === 1 ? 1 : mode === 2 ? 1 - THREE.MathUtils.smoothstep(p, 0, .28) : THREE.MathUtils.smoothstep(p, .68, 1);
    hatch.rotation.x = open * 1.88;
    arms.forEach((arm, i) => {
      const side = i === 0 ? -1 : 1;
      arm.rotation.z = side * (.18 + .04 * beat + cheer * (1.31 + .21 * Math.sin(time * 8 + i)));
      arm.rotation.x = -.12 - .13 * wobble;
    });
    const blinkIndex = (time + .8) % 3.37 > 3.22 ? 1 : 0;
    for (let i = 0; i < faces.length; i++) {
      faces[i][0].visible = mode === i && blinkIndex === 0;
      faces[i][1].visible = mode === i && blinkIndex === 1;
    }
  }
  animate(0, 'scan', 0);
  return { group, animate };
}
