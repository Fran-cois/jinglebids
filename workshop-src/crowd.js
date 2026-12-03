import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const ball = new THREE.SphereGeometry(1, 14, 10);
const stick = new THREE.CylinderGeometry(1, 1, 1, 12);
const box = new THREE.BoxGeometry(1, 1, 1);
const cap = new THREE.ConeGeometry(1, 1, 20);
const cup = new THREE.LatheGeometry([
  new THREE.Vector2(.03, 0), new THREE.Vector2(.135, 0),
  new THREE.Vector2(.14, .025), new THREE.Vector2(.112, .046),
  new THREE.Vector2(.07, .094), new THREE.Vector2(.045, .12),
  new THREE.Vector2(.03, .12),
], 20);
const paint = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: .69 });
const ivory = '#fff6db';
const ink = '#29243b';
const coats = ['#177669', '#ae4238', '#447b94', '#be7930', '#50689a'];
const caps = ['#cc4436', '#24866b', '#efbe53', '#9c3d4c', '#197977'];
const skin = ['#fcc69a', '#b97653', '#e7a474', '#cf8c68'];

function part(parent, shape, color, x, y, z, sx, sy, sz, tilt = 0) {
  const mesh = new THREE.Mesh(shape);
  mesh.userData.paint = color;
  mesh.position.set(x, y, z);
  mesh.scale.set(sx, sy, sz);
  mesh.rotation.z = tilt;
  parent.add(mesh);
  return mesh;
}
function oval(parent, color, x, y, z, sx, sy, sz, tilt = 0) {
  return part(parent, ball, color, x, y, z, sx, sy, sz, tilt);
}
function rod(parent, color, from, to, radius) {
  const a = new THREE.Vector3(...from);
  const b = new THREE.Vector3(...to);
  const length = b.distanceTo(a);
  const mesh = part(parent, stick, color, 0, 0, 0, radius, length, radius);
  mesh.position.copy(a).lerp(b, .5);
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), b.sub(a).normalize());
}
function plunger(parent, x, y, tilt) {
  const tool = new THREE.Group();
  tool.position.set(x, y, .06);
  tool.rotation.z = tilt;
  parent.add(tool);
  rod(tool, '#a35c30', [0, -.09, 0], [0, .39, 0], .022);
  const suction = part(tool, cup, '#b73831', 0, .49, 0, 1, 1, 1);
  suction.rotation.x = Math.PI;
}

// Bake the paint and all the small features into one draw call per moving part.
function bake(parts) {
  parts.updateMatrixWorld(true);
  const tiles = [];
  parts.traverse(node => {
    if (!node.isMesh) return;
    const geometry = node.geometry.clone().applyMatrix4(node.matrixWorld);
    geometry.deleteAttribute('uv');
    const color = new THREE.Color(node.userData.paint);
    const colors = new Float32Array(geometry.attributes.position.count * 3);
    for (let i = 0; i < colors.length; i += 3) color.toArray(colors, i);
    geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    tiles.push(geometry);
  });
  const result = new THREE.Mesh(mergeGeometries(tiles), paint);
  for (const tile of tiles) tile.dispose();
  result.castShadow = true;
  result.receiveShadow = true;
  return result;
}

function bunny(index) {
  const body = new THREE.Group();
  const head = new THREE.Group();
  const crooked = index % 2 ? 1 : -1;
  oval(body, ivory, 0, .33, .01, .22, .29, .18);
  oval(body, '#f2d4b8', 0, .29, .13, .14, .16, .055);
  oval(body, '#fffafa', .02, .24, -.17, .095, .09, .09);
  for (const side of [-1, 1]) {
    oval(body, ivory, side * .132, .076, .06, .105, .078, .16, -.12 * side);
    const reach = side === crooked ? .57 : .42;
    oval(body, ivory, side * .207, .402, .012, .073, .16, .077, -side * .68);
    oval(body, ivory, side * .279, reach, .045, .075, .105, .08, side * .30);
  }
  if (index % 3 === 0) plunger(body, crooked * .285, .57, -.32 * crooked);
  oval(head, ivory, 0, .02, .01, .239, .226, .188);
  for (const side of [-1, 1]) {
    const tilt = side * (-.22 - .16 * (side === crooked));
    const ear = oval(head, ivory, side * .127, .30, -.036, .081, .213, .058, tilt);
    const inside = oval(head, '#f3989b', side * .129, .314, .005, .045, .155, .024, tilt);
    ear.rotation.x = inside.rotation.x = side * .15;
    oval(head, '#dbc9d4', .092 * side, .095 + .012 * side, .142, .097, .099, .068);
    oval(head, '#fffdfa', .092 * side, .105 + .012 * side, .166, .089, .095, .07);
    oval(head, '#64a6ac', .092 * side - side * .016, .114 + .019 * side, .221, .043, .048, .023);
    oval(head, ink, .092 * side - side * .022, .117 + .019 * side, .238, .024, .031, .012);
    oval(head, '#ffffff', .092 * side - .012 - side * .022, .132 + .019 * side, .249, .009, .01, .007);
  }
  const shout = index % 3 !== 2;
  oval(head, '#332231', 0, -.073, .169, shout ? .124 : .093, shout ? .113 : .067, .039, .16 * crooked);
  oval(head, '#df7786', .012, shout ? -.148 : -.105, .192, shout ? .081 : .051, .028, .02, .19 * crooked);
  if (index % 4 === 3) oval(head, '#ed9398', .040, -.158, .210, .036, .064, .022, .32);
  if (index === 2) {
    // The culprit makes off with a carrot almost as big as its head.
    const carrot = new THREE.Group();
    carrot.position.set(.13, .46, .21);
    carrot.rotation.z = -1.08;
    body.add(carrot);
    part(carrot, cap, '#fb8832', 0, 0, 0, .072, .34, .071, Math.PI);
    for (const leaf of [-1, 0, 1]) oval(carrot, '#367e47', leaf * .025, .21, 0, .024, .077, .018, -leaf * .4);
  }
  for (const side of [-1, 1]) {
    part(head, box, '#fff6d5', side * .031, -.032, .201, .051, .059, .023, .06 * side);
  }
  oval(head, '#f5ae9f', 0, .019, .218, .043, .027, .027);
  const group = new THREE.Group();
  const face = bake(head);
  group.add(bake(body), face);
  face.position.y = .61;
  return { group, face };
}

function helper(index) {
  const body = new THREE.Group();
  const head = new THREE.Group();
  const coat = coats[index % coats.length];
  const hat = caps[index % caps.length];
  const cheek = skin[index % skin.length];
  oval(body, coat, 0, .36, 0, .201, .247, .152);
  oval(body, '#493e37', 0, .285, .005, .199, .055, .153);
  part(body, box, '#eeb351', 0, .285, .153, .069, .057, .025);
  for (const side of [-1, 1]) {
    oval(body, '#2b4947', side * .095, .134, .004, .064, .115, .063);
    oval(body, '#674131', side * .1, .063, .05, .09, .063, .13);
    oval(body, coat, side * .182, .405, .008, .076, .119, .076, side * .48);
    oval(body, '#ecc16b', side * .225, .334 + .132 * (side > 0), .096, .066, .07, .073);
    oval(head, cheek, side * .183, .0, .004, .095, .048, .053, side * .50);
  }
  oval(head, cheek, 0, 0, .012, .181, .176, .156);
  for (const side of [-1, 1]) {
    oval(head, '#3a3235', side * .071, .032, .154, .021, .034, .012);
    oval(head, '#d78069', side * .101, -.032, .132, .048, .028, .015);
  }
  oval(head, '#e69a72', 0, -.004, .173, .063, .055, .061);
  oval(head, '#8e5446', .003, -.081, .145, .032, .016, .012, .12);
  oval(head, hat, 0, .13, 0, .206, .085, .172);
  part(head, cap, hat, -.037, .247, -.01, .188, .319, .161, .23);
  oval(head, '#ffda82', -.077, .403, -.008, .041, .04, .042);
  if (index % 3 === 1) plunger(body, .219, .455, -.29);
  const group = new THREE.Group();
  const face = bake(head);
  group.add(bake(body), face);
  face.position.y = .659;
  return { group, face };
}

// Sightlines leave the front of the workbench open. Clusters look at each other,
// at the patient, or at the visitor who rang the bell.
const places = [
  // Kind, floor X/Z, facing angle, scale
  ['elf', -2.80, -.60, 1.08, .95],
  ['bun', -2.75, .10, 1.12, .85],
  ['elf', -2.79, 1.12, .53, 1.04],
  ['bun', -2.06, 1.54, .58, .92],
  ['elf', -1.40, 1.78, .08, .82],
  ['bun', -.74, 1.70, .29, .72],
  ['elf', .74, 1.73, -.52, .78],
  ['bun', 1.49, 1.62, .49, 1.08],
  ['bun', 2.04, 1.32, -.21, .71],
  ['elf', 2.58, 1.17, -.68, .87],
  ['bun', 2.81, .49, .19, .98],
  ['elf', 2.52, -.24, -.90, .90],
  ['bun', 1.83, -.63, -.65, .87],
  ['elf', .43, -1.54, .31, .87],
  ['bun', -.17, -1.53, .61, .97],
  ['elf', -.79, -1.42, .53, .88],
  ['bun', 2.40, -1.03, .38, .82],
];

export function makeCrowd() {
  const group = new THREE.Group();
  let rabbits = 0, elves = 0;
  const actors = places.map(([kind, x, z, yaw, size], i) => {
    const rabbit = kind === 'bun';
    const actor = rabbit ? bunny(rabbits++) : helper(elves++);
    group.add(actor.group);
    actor.group.position.set(x, .007, z);
    return { ...actor, rabbit, runner: i === 5 || i === 6, onToolbox: i === places.length - 1, x, z, yaw, size, offset: i * 2.39996, delay: ((i * 3) % places.length) * .032 };
  });
  const bidders = actors.map(({ group, face, rabbit }) => {
    const anchor = new THREE.Object3D();
    if (rabbit) anchor.position.set(0, .54, -.025);
    else anchor.position.set(-.077, .47, -.008);
    face.add(anchor);
    return { kind: rabbit ? 'rabbit' : 'lutin', anchor, group };
  });

  function animate(time, phase, alarmTime) {
    for (const actor of actors) {
      if (!actor.group.visible) continue;
      const { group: model, face, rabbit, x, z, yaw, size, offset, delay } = actor;
      const t = time * (rabbit ? 3.1 : 2.4) + offset;
      const alarm = alarmTime - delay;
      const frenzy = alarm >= 0 && alarm < 3.7 ? Math.min(alarm * 6, 1, (3.7 - alarm) * 2) : 0;
      const skip = Math.max(0, Math.sin(t * (rabbit ? 1.45 : .95)));
      let hop = skip * skip * (rabbit ? .09 : .025) +
        frenzy * Math.abs(Math.sin(alarm * 6.7)) * (rabbit ? .79 : .32);
      const shuffle = Math.sin(t * .58) * (rabbit ? .036 : .013) + frenzy * Math.sin(alarm * 4 + offset) * .115;
      let floorX = x, floorZ = z, facing = yaw, roll = 0;
      const floorY = actor.onToolbox ? .495 : .007;
      if (actor.runner) {
        const lap = time * 1.22 + (rabbit ? .6 : -.68);
        floorX = Math.sin(lap) * .85;
        floorZ = 1.53 + Math.cos(lap) * .24;
        facing = Math.atan2(Math.cos(lap) * .85, -Math.sin(lap) * .24);
        hop += .14 * Math.abs(Math.sin(lap * 4));
      }
      if (actor.onToolbox && (frenzy || phase === 'reboot')) {
        const flip = ((frenzy ? alarm : time) * .87) % 1;
        const arc = Math.sin(flip * Math.PI);
        roll = flip * Math.PI * 2;
        hop += arc * .91;
      }
      model.position.set(floorX + shuffle, floorY + hop, floorZ + Math.sin(t * .78) * frenzy * .10);
      model.rotation.set(.035 * Math.cos(t), facing + .16 * Math.sin(t * .39) + frenzy * .72 * Math.sin(alarm * 4), roll - .06 * Math.sin(t) - frenzy * .22 * Math.cos(alarm * 7));
      const squash = frenzy * .09 * Math.cos(alarm * 13.4);
      model.scale.set(size * (1 - squash * .5), size * (1 + squash), size);
      face.rotation.z = .085 * Math.sin(t + .2) + (phase === 'reboot' ? .10 : 0) + frenzy * .21 * Math.sin(t * 2.5);
      face.rotation.y = Math.sin(t * .63) * .12;
    }
  }
  return { group, animate, bidders };
}
