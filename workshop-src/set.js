import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

// A miniature workbench, built at the same scale as the crew (floor at y = 0).
export function makeWorkshopSet() {
  const group = new THREE.Group();
  group.name = 'North Pole workshop';
  const scenery = new THREE.Group();
  const paint = (color, roughness = .73, metalness = 0) => new THREE.MeshStandardMaterial({ color, roughness, metalness });
  const spruce = paint(0x235851), deepGreen = paint(0x17423f), mint = paint(0x75b4a1);
  const brass = paint(0xe5ac5c, .5, .28), brassEdge = paint(0xffcf82, .42, .24);
  const walnut = paint(0x865037), honey = paint(0xcf8a50), maple = paint(0xe2ab77);
  const scarlet = paint(0xce4b3b), brick = paint(0xa7352d), cream = paint(0xffebc6);
  const steel = paint(0x91a9a2, .45, .35), gunmetal = paint(0x354c49);
  const lampGlass = paint(0xffe6a0);
  lampGlass.emissive.setHex(0xffbf55);
  lampGlass.emissiveIntensity = .9;

  function mesh(parent, material, geometry, x, y, z) {
    const item = new THREE.Mesh(geometry, material);
    item.position.set(x, y, z);
    parent.add(item);
    return item;
  }
  function box(parent, material, x, y, z, width, height, depth, radius = .025) {
    const bevel = Math.min(radius, width / 2, height / 2, depth / 2);
    return mesh(parent, material, new RoundedBoxGeometry(width, height, depth, 1, bevel), x, y, z);
  }
  function cylinder(parent, material, x, y, z, top, bottom, height, sides = 16) {
    return mesh(parent, material, new THREE.CylinderGeometry(top, bottom, height, sides), x, y, z);
  }
  function bulb(parent, material, x, y, z, sx, sy = sx, sz = sx) {
    const part = mesh(parent, material, new THREE.SphereGeometry(1, 12, 8), x, y, z);
    part.scale.set(sx, sy, sz);
    return part;
  }
  function rod(parent, material, start, end, radius, sides = 8) {
    const a = new THREE.Vector3(...start), b = new THREE.Vector3(...end);
    const direction = b.sub(a);
    const part = cylinder(parent, material, 0, 0, 0, radius, radius, direction.length(), sides);
    part.position.copy(a).addScaledVector(direction, .5);
    part.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction.normalize());
    return part;
  }
  function wire(parent, material, points, radius) {
    const path = new THREE.CatmullRomCurve3(points.map(p => new THREE.Vector3(...p)));
    return mesh(parent, material, new THREE.TubeGeometry(path, points.length * 3, radius, 6, false), 0, 0, 0);
  }
  function disk(parent, material, x, y, z, radius, height = .022) {
    const cap = cylinder(parent, material, x, y, z, radius, radius, height, 12);
    cap.rotation.x = Math.PI / 2;
    return cap;
  }
  function mount(x, y, z) {
    const assembly = new THREE.Group();
    assembly.position.set(x, y, z);
    scenery.add(assembly);
    return assembly;
  }

  // Walnut deck framed with two lines of brass on a deep green cast-iron base.
  box(scenery, deepGreen, 0, -.30, 0, 6.43, .22, 4.01, .10);
  box(scenery, brass, 0, -.23, 0, 6.56, .075, 4.14, .035);
  box(scenery, spruce, 0, -.163, 0, 6.60, .177, 4.18, .079);
  box(scenery, brassEdge, 0, -.092, 0, 6.50, .052, 4.08, .023);
  box(scenery, walnut, 0, -.061, 0, 6.42, .090, 4.00, .038);
  const woods = [0xbe855b, 0xc98e61, 0xc48b60, 0xc99568].map(c => paint(c));
  const woodGrain = paint(0xb27c55);
  for (let lane = 0; lane < 9; lane++) {
    const z = (lane - 4) * .437;
    const width = lane === 0 || lane === 8 ? 6.29 : 6.39;
    const joint = [-1.4, .58, -2.04, .98][lane % 4];
    for (const [left, right, shade] of [[-width / 2, joint - .008, lane], [joint + .008, width / 2, lane + 1]]) {
      box(scenery, woods[shade % woods.length], (left + right) / 2, -.025, z, right - left, .05, .428, .018);
    }
    const x = [-2.3, .92, -1.11, 1.7][lane % 4];
    bulb(scenery, woodGrain, x, .001, z - .08, .26, .002, .010);
  }
  for (const x of [-2.91, -1.91, 1.91, 2.91]) disk(scenery, brass, x, -.153, 2.085, .038);
  for (const z of [-1.70, 1.70]) {
    const rivet = disk(scenery, brass, 3.292, -.156, z, .038);
    rivet.rotation.set(0, 0, Math.PI / 2);
  }

  // Joinery, two working drawers and a lower shelf leave the table visually light.
  for (const x of [-.99, .99]) for (const z of [-.39, .39]) {
    box(scenery, honey, x, .36, z, .17, .71, .17);
    box(scenery, deepGreen, x, .066, z, .183, .122, .183, .015);
  }
  box(scenery, walnut, 0, .22, 0, 2.08, .075, .77);
  box(scenery, honey, 0, .265, -.03, 2.0, .05, .67, .012);
  for (const x of [-1.01, 1.01]) box(scenery, walnut, x, .58, 0, .13, .22, .89, .014);
  box(scenery, walnut, 0, .594, .410, 2.12, .225, .12);
  for (const x of [-.50, .50]) {
    box(scenery, spruce, x, .593, .478, .93, .165, .06, .016);
    for (const dx of [-.10, .10]) disk(scenery, brass, x + dx, .599, .520, .028);
    rod(scenery, brassEdge, [x - .10, .60, .535], [x + .10, .60, .535], .019);
  }
  box(scenery, walnut, 0, .713, 0, 2.42, .11, 1.135, .035);
  box(scenery, maple, 0, .765, 0, 2.45, .09, 1.15, .034);
  box(scenery, deepGreen, 0, .816, .015, 1.67, .014, .77, .006);
  for (const x of [-1.07, 1.07]) {
    for (const z of [-.435, .435]) cylinder(scenery, brass, x, .809, z, .029, .029, .01, 8);
  }

  // A freestanding peg rack makes tools legible against a single painted panel.
  const rack = mount(-1.69, 0, -1.48);
  rack.rotation.y = .08;
  for (const x of [-.78, .78]) {
    box(rack, walnut, x, .91, 0, .112, 1.79, .13);
    box(rack, spruce, x, .059, 0, .23, .11, .38, .035);
  }
  box(rack, honey, 0, 1.17, 0, 1.86, 1.17, .14, .045);
  box(rack, spruce, 0, 1.17, .075, 1.69, 1.005, .045, .023);
  for (let col = -4; col <= 4; col++) for (let row = -2; row <= 2; row++) {
    disk(rack, deepGreen, col * .17, 1.18 + row * .172, .102, .017, .008);
  }
  // Oversized spanner with forked jaws, turned driver and ball-peen hammer.
  const z = .15;
  rod(rack, steel, [-.52, .91, z], [-.46, 1.37, z], .044);
  disk(rack, steel, -.52, .91, z, .060, .055);
  disk(rack, deepGreen, -.52, .91, z + .032, .022, .007);
  bulb(rack, steel, -.46, 1.37, z, .09, .057, .044);
  rod(rack, steel, [-.520, 1.37, z], [-.55, 1.48, z], .034);
  rod(rack, steel, [-.402, 1.37, z], [-.37, 1.46, z], .034);
  rod(rack, steel, [-.064, .91, z], [-.064, 1.34, z], .021);
  box(rack, scarlet, -.064, 1.39, z, .098, .235, .084, .036);
  box(rack, brassEdge, -.064, 1.30, z, .101, .034, .09, .009);
  rod(rack, honey, [.332, .90, z], [.441, 1.40, z], .037);
  const hammerHead = box(rack, steel, .441, 1.41, z, .27, .117, .109, .025);
  hammerHead.rotation.z = -.19;
  box(rack, maple, 0, .72, .169, 1.94, .08, .26);
  for (const x of [-.21, 0, .21]) cylinder(rack, brass, x + .24, .81, .19, .035, .043, .094, 8);
  // Warm little colored bulbs hang in a gentle arc across the rack's cap.
  wire(rack, gunmetal, [[-.85,1.76,.10], [-.43,1.69,.13], [0,1.65,.15], [.43,1.69,.13], [.85,1.76,.10]], .011);
  const fairyLamps = [scarlet, lampGlass, mint];
  for (let i = 0; i < 7; i++) {
    const x = (i - 3) * .245, y = 1.654 + .12 * x * x;
    bulb(rack, fairyLamps[i % 3], x, y - .04, .155, .037, .055, .036);
  }

  // Counterweighted anglepoise fixture. The diffuser is visible from the front.
  const lamp = mount(1.37, 0, -1.32);
  cylinder(lamp, deepGreen, 0, .09, 0, .22, .28, .18, 22);
  cylinder(lamp, brass, 0, .20, 0, .108, .14, .09);
  rod(lamp, spruce, [0,.23,0], [0,1.18,0], .068, 14);
  const elbow = [.15,1.90,-.05], pivot = [0,1.11,0], neck = [-.52,1.98,.20];
  for (const offset of [-.048, .048]) {
    rod(lamp, scarlet, [offset,pivot[1],0], [elbow[0] + offset,elbow[1],elbow[2]], .026);
    rod(lamp, scarlet, [elbow[0],elbow[1] + offset,elbow[2]], [neck[0],neck[1] + offset,neck[2]], .028);
  }
  for (const [x,y,z] of [pivot,elbow,neck]) {
    disk(lamp, brick, x, y, z, .083, .105);
    disk(lamp, brassEdge, x, y, z + .063, .041, .018);
  }
  const shade = new THREE.Group();
  shade.position.set(neck[0] - .07, neck[1] - .13, neck[2] + .02);
  shade.rotation.z = -.36;
  shade.rotation.x = -.35;
  lamp.add(shade);
  cylinder(shade, brick, 0, .057, 0, .082, .10, .095);
  cylinder(shade, scarlet, 0, -.053, 0, .100, .248, .143, 28);
  cylinder(shade, brassEdge, 0, -.125, 0, .248, .254, .022, 28);
  cylinder(shade, lampGlass, 0, -.137, 0, .232, .229, .008, 28);
  bulb(shade, lampGlass, 0, -.136, 0, .085, .027, .085);

  // Portable enamel toolbox with a holiday parcel leaning against it.
  const chest = mount(2.40, 0, -1.11);
  chest.rotation.y = -.255;
  box(chest, brick, 0, .211, 0, .82, .393, .57, .05);
  box(chest, scarlet, 0, .424, 0, .85, .126, .593, .052);
  box(chest, deepGreen, 0, .356, 0, .834, .027, .578, .013);
  for (const x of [-.24, .24]) box(chest, brassEdge, x, .357, .29, .077, .105, .055, .019);
  wire(chest, gunmetal, [[-.16,.48,0],[-.154,.57,0],[-.10,.59,0],[.10,.59,0],[.154,.57,0],[.16,.48,0]], .026);
  const parcel = mount(2.67, .135, -.62);
  parcel.rotation.y = .20;
  box(parcel, cream, 0, 0, 0, .37, .268, .31, .018);
  box(parcel, scarlet, 0, 0, 0, .063, .275, .315, .008);
  box(parcel, scarlet, 0, .138, 0, .371, .01, .047, .004);

  // The toolbox acrobat has a very good reason for jumping up here.
  const bellPost = mount(2.81, 0, -1.60);
  cylinder(bellPost, deepGreen, 0, .08, 0, .14, .17, .16);
  cylinder(bellPost, spruce, 0, 1.06, 0, .045, .052, 1.98);
  wire(bellPost, spruce, [[0,1.96,0],[0,2.1,0],[-.08,2.19,0],[-.21,2.18,.06],[-.31,2.11,.12]], .044);
  const bell = new THREE.Group();
  bell.position.set(2.50, 2.12, -1.48);
  group.add(bell);
  cylinder(bell, brick, 0, -.047, 0, .031, .031, .09);
  const bellProfile = [[.022,-.075],[.066,-.085],[.085,-.119],[.097,-.196],[.117,-.247],[.151,-.272],[.153,-.288],[.139,-.289],[.112,-.267],[.082,-.217],[.073,-.147],[.046,-.108]];
  const shell = mesh(bell, brass, new THREE.LatheGeometry(bellProfile.map(([x,y]) => new THREE.Vector2(x,y)), 24), 0, 0, 0);
  shell.castShadow = true;
  bulb(bell, gunmetal, 0, -.30, 0, .045);

  // Batch the fixed pieces by material, including shadow geometry on mobile.
  scenery.updateMatrixWorld(true);
  const byMaterial = new Map();
  scenery.traverse(part => {
    if (!part.isMesh) return;
    const source = part.geometry;
    const geometry = source.index ? source.toNonIndexed() : source;
    geometry.applyMatrix4(part.matrixWorld);
    if (!byMaterial.has(part.material)) byMaterial.set(part.material, []);
    byMaterial.get(part.material).push(geometry);
    if (source !== geometry) source.dispose();
  });
  for (const [material, parts] of byMaterial) {
    const geometry = mergeGeometries(parts);
    const batch = new THREE.Mesh(geometry, material);
    batch.castShadow = true;
    batch.receiveShadow = true;
    group.add(batch);
    parts.forEach(part => part.dispose());
  }
  return {
    group,
    animate(time, phase, progress, alarm = -1) {
      bell.rotation.z = alarm >= 0 && alarm < 3.8 ? .75 * Math.cos(alarm * 16) * Math.exp(-alarm * 1.2) : 0;
      lampGlass.emissiveIntensity = .90 + .065 * Math.sin(time * 2.3) + (phase === 'reboot' ? .13 : 0);
    },
  };
}
