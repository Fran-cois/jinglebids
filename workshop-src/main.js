import * as THREE from 'three';
import { makeWorkshopSet } from './set.js';
import { makeLutin } from './lutins.js';
import { makeRobot } from './robot.js';
import { makeCrowd } from './crowd.js';
import { makeBidBubbles } from './bid-bubbles.js';
import { connectRoster } from './roster.js';

const tickets = [
  { name: 'Parcel sorter', fault: 'Keeps sending its own toolbox to Helsinki.', notes: ['The crew is checking the routing chip.', 'A lutin is fitting a fresh routing chip.', 'The toolbox is staying right here.'] },
  { name: 'Carrot counter', fault: 'Counts the same carrot every time a rabbit blinks.', notes: ['The scanner found a very hungry loop.', 'The crew is untangling the counter.', 'One carrot, one count. The rabbits object.'] },
  { name: 'Carol compiler', fault: 'Gets stuck on the first “fa” of every carol.', notes: ['The crew is listening for the missing “la”.', 'The lutins are tuning the voice circuit.', 'All eight notes are back in tune.'] },
];
const phases = ['scan', 'repair', 'reboot'];
const scanEnd = 4;
const repairEnd = 11;
const ticketEnd = 16;
const $ = id => document.getElementById(id);
const frame = $('scene-frame');

function effects() {
  // A single instanced mesh carries both solder sparks and the bell's shower of festive scraps.
  const bits = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1),
    new THREE.MeshBasicMaterial({ toneMapped: false }), 52);
  bits.frustumCulled = false;
  const transform = new THREE.Object3D();
  const colors = ['#e76142', '#ffce59', '#2d998f', '#fff9cb'];
  for (let i = 0; i < bits.count; i++) {
    bits.setColorAt(i, new THREE.Color(i < 12 ? (i % 2 ? '#ffb948' : '#fff3bb') : colors[i % 4]));
  }
  function animate(time, phase, progress, alarm, torch) {
    for (let i = 0; i < bits.count; i++) {
      let size = 0;
      const a = i * 2.4;
      if (i < 12 && phase === 'repair') {
        const age = (time * 2.3 + i * .0833) % 1;
        size = Math.max(0, 1 - age) * (.8 + .2 * Math.sin(time * 17));
        transform.position.set(torch.x + .34 * Math.sin(a) * age, torch.y + .53 * age - .43 * age * age, torch.z + .39 * Math.cos(a) * age);
        transform.rotation.set(a, a, a + age);
        transform.scale.set(.012 * size, .072 * size, .012 * size);
      } else if (i >= 12) {
        const burst = alarm >= 0 && alarm < 3.2;
        const age = (burst ? alarm / 2.3 : phase === 'reboot' ? progress * 1.55 : -1) - (i % 8) * .026;
        if (age >= 0 && age < 1) {
          size = Math.min(1, age * 10, (1 - age) * 5);
          const radius = age * (1.0 + (i % 5) * .39) * (burst ? 1.4 : 1);
          transform.position.set(Math.sin(a) * radius, 1.47 + age * (5.5 + Math.sin(a)) - 6 * age * age, Math.cos(a) * radius);
          transform.rotation.set(a + age * 8, a - age * 5, age * 4);
        }
        transform.scale.set(.044 * size, .066 * size, .018 * size);
      } else {
        transform.scale.setScalar(0);
      }
      transform.updateMatrix();
      bits.setMatrixAt(i, transform.matrix);
    }
    bits.instanceMatrix.needsUpdate = true;
  }
  return { mesh: bits, animate };
}

function launch(roster) {
  const motionPreference = matchMedia('(prefers-reduced-motion: reduce)');
  const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'low-power' });
  renderer.setClearColor(0, 0);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.65));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;

  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight('#fff7e2', '#b8c8bc', 1.75));
  const key = new THREE.DirectionalLight('#fff0d4', 2.25);
  key.position.set(-3.1, 6.8, 4.7);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  Object.assign(key.shadow.camera, { left: -4.8, right: 4.8, top: 4.7, bottom: -4.7, near: .5, far: 17 });
  key.shadow.bias = -.0007;
  key.shadow.normalBias = .018;
  key.shadow.radius = 3;
  scene.add(key);
  const rim = new THREE.DirectionalLight('#d4fff8', 1.15);
  rim.position.set(1, 4, -4);
  scene.add(rim);

  const ground = new THREE.Mesh(new THREE.PlaneGeometry(200, 200),
    new THREE.ShadowMaterial({ opacity: .16, depthWrite: false }));
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = -.412;
  ground.receiveShadow = true;
  scene.add(ground);

  const bench = makeWorkshopSet();
  const patient = makeRobot();
  patient.group.position.set(0, .812, .02);
  const crowd = makeCrowd();
  const particles = effects();
  scene.add(bench.group, patient.group, crowd.group, particles.mesh);
  const crew = [
    { role: 'mechanic', coat: '#168379', hat: '#d34a39', skin: '#ffcb9c', x: -1.16, z: -.08, yaw: 1.30 },
    { role: 'welder', coat: '#a43e2d', hat: '#285e59', skin: '#d38e66', x: 1.14, z: .04, yaw: -1.51 },
    { role: 'diagnostician', coat: '#526b9a', hat: '#e4a537', skin: '#daa176', x: -.80, z: .96, yaw: 2.23 },
  ].map(data => {
    const lutin = makeLutin(data);
    lutin.group.scale.setScalar(1.13);
    lutin.group.position.set(data.x, .013, data.z);
    lutin.group.rotation.y = data.yaw;
    scene.add(lutin.group);
    return lutin;
  });

  // Fill the active workbench first. The remaining places fan out across the
  // floor so even a two-supplier marketplace has both a lutin and a rabbit.
  const workers = crew.map(lutin => ({group: lutin.group, anchor: lutin.speechAnchor, kind: 'lutin'}));
  const audience = crowd.bidders;
  const cast = [workers[0], audience[7], workers[1], audience[16], workers[2],
    ...[4, 10, 2, 3, 9, 14, 0, 5, 11, 12, 6, 8, 13, 1, 15].map(i => audience[i])];
  for (const actor of cast) actor.group.visible = false;
  const bubbles = makeBidBubbles($('bid-layer'));
  let occupants = 0;
  const torchTip = crew.find(lutin => lutin.toolTip).toolTip;
  const torchPosition = new THREE.Vector3();
  const camera = new THREE.OrthographicCamera(-4, 4, 3, -3, .1, 70);
  const defaultYaw = .45;
  let yaw = defaultYaw, elevation = .46, closeUp = false;
  const target = new THREE.Vector3(0, .73, 0);
  function updateCamera() {
    const width = Math.max(1, frame.clientWidth);
    const height = Math.max(1, frame.clientHeight);
    const ratio = width / height;
    const spread = Math.max(4.64, (Math.abs(Math.cos(yaw)) * 6.65 + Math.abs(Math.sin(yaw)) * 4.28 + .67) / ratio);
    const heightInScene = spread * (closeUp ? .61 : occupants > 0 && occupants < 5 ? .86 : 1);
    target.y = closeUp ? 1.04 : .73;
    camera.top = heightInScene / 2;
    camera.bottom = -heightInScene / 2;
    camera.left = -heightInScene * ratio / 2;
    camera.right = -camera.left;
    camera.position.set(target.x + 12 * Math.sin(yaw) * Math.cos(elevation),
      target.y + 12 * Math.sin(elevation), target.z + 12 * Math.cos(yaw) * Math.cos(elevation));
    camera.lookAt(target);
    camera.updateProjectionMatrix();
  }
  function turn(delta) {
    yaw = THREE.MathUtils.clamp(yaw + delta, -1.28, 1.42);
    updateCamera();
    requestDraw();
  }

  const canvas = renderer.domElement;
  canvas.tabIndex = 0;
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', 'Animated 3D workshop. Each lutin or rabbit represents a registered supplier. Speech bubbles show their latest bid or readiness to bid. Drag or use the arrow keys to rotate.');
  frame.append(canvas);
  let pointer = null;
  canvas.addEventListener('pointerdown', event => {
    if (pointer || event.button !== 0) return;
    pointer = { id: event.pointerId, x: event.clientX, y: event.clientY, yaw, elevation };
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointermove', event => {
    if (pointer?.id !== event.pointerId) return;
    yaw = THREE.MathUtils.clamp(pointer.yaw - (event.clientX - pointer.x) * .008, -1.28, 1.42);
    elevation = THREE.MathUtils.clamp(pointer.elevation + (event.clientY - pointer.y) * .004, .28, .70);
    updateCamera();
    requestDraw();
  });
  for (const event of ['pointerup', 'pointercancel', 'lostpointercapture']) {
    canvas.addEventListener(event, e => { if (pointer?.id === e.pointerId) pointer = null; });
  }
  canvas.addEventListener('keydown', event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home'].includes(event.key)) return;
    event.preventDefault();
    if (event.key === 'Home') resetCamera();
    else turn(event.key === 'ArrowLeft' ? -.21 : .21);
  });
  function setCloseUp(value) {
    closeUp = value;
    $('close-up').setAttribute('aria-pressed', String(value));
    updateCamera();
    requestDraw();
  }
  $('close-up').onclick = () => setCloseUp(!closeUp);
  function resetCamera() { yaw = defaultYaw; elevation = .46; setCloseUp(false); }
  $('turn-left').onclick = () => turn(-.21);
  $('turn-right').onclick = () => turn(.21);
  $('home-view').onclick = resetCamera;

  let time = .68, elapsed = 0, ticket = 0, issued = 1, alarmAt = -100;
  let previousState = '', paused = motionPreference.matches, visible = true, failed = false;
  let lastTime = null, scheduled = 0;
  const ticketId = $('ticket-id');
  const steps = [...document.querySelectorAll('[data-phase]')];
  function updateTicket(phaseIndex) {
    if (!ticketId) return;
    const state = issued + '-' + phaseIndex + '-' + Boolean(occupants);
    if (state === previousState) return;
    previousState = state;
    const job = tickets[ticket];
    ticketId.textContent = 'JB–' + String(issued).padStart(3, '0');
    $('job-name').textContent = job.name;
    $('job-fault').textContent = job.fault;
    $('work-note').textContent = occupants ? job.notes[phaseIndex] : 'The robot is waiting for a repair crew.';
    steps.forEach((step, i) => {
      if (i === phaseIndex) step.setAttribute('aria-current', 'step');
      else step.removeAttribute('aria-current');
      step.classList.toggle('past', i < phaseIndex);
    });
  }
  function switchTicket() {
    ticket = (ticket + 1) % tickets.length;
    issued++;
    elapsed = 0;
    updateTicket(0);
  }
  $('next-agent')?.addEventListener('click', () => {
    switchTicket();
    $('crew-announcement').textContent = tickets[ticket].name + ' is on the workbench.';
    requestDraw();
  });
  let audioContext;
  function ringBell() {
    // Sound starts only in response to a visitor ringing the bell.
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) return;
    audioContext ??= new Audio();
    if (audioContext.state === 'suspended') audioContext.resume().catch(() => {});
    const now = audioContext.currentTime;
    for (const [delay, strike] of [[0, 1], [.19, .62]]) {
      for (const [frequency, amplitude] of [[841, .075], [1901, .028], [2410, .017]]) {
        const overtone = audioContext.createOscillator(), envelope = audioContext.createGain();
        overtone.frequency.value = frequency;
        const start = now + delay;
        envelope.gain.setValueAtTime(.0001, start);
        envelope.gain.exponentialRampToValueAtTime(amplitude * strike, start + .008);
        envelope.gain.exponentialRampToValueAtTime(.0001, start + .8);
        overtone.connect(envelope).connect(audioContext.destination);
        overtone.onended = () => { overtone.disconnect(); envelope.disconnect(); };
        overtone.start(start);
        overtone.stop(start + .82);
      }
    }
  }
  $('chaos')?.addEventListener('click', () => {
    // When the user pauses, let them pose the crowd mid-jump like a toy photograph.
    alarmAt = time - (paused ? .79 : 0);
    $('crew-announcement').textContent = occupants > 1 ? 'Break bell! The rabbits are bouncing across the workbench.' : 'The break bell rang.';
    requestDraw();
    ringBell();
  });
  function setPaused(value) {
    paused = value;
    lastTime = null;
    $('playback').dataset.paused = String(paused);
    $('playback').querySelector('span').textContent = paused ? 'Play' : 'Pause';
    $('playback').setAttribute('aria-label', paused ? 'Play workshop animation' : 'Pause workshop animation');
    requestDraw();
  }
  $('playback').onclick = () => setPaused(!paused);
  motionPreference.addEventListener('change', event => setPaused(event.matches));

  function render(now) {
    scheduled = 0;
    if (!visible || document.hidden || failed) { lastTime = null; return; }
    const dt = lastTime === null ? 0 : Math.min((now - lastTime) / 1000, .12);
    lastTime = now;
    if (!paused) {
      time += dt;
      if (occupants) elapsed += dt;
      if (elapsed >= ticketEnd) switchTicket();
    }
    const index = elapsed < scanEnd ? 0 : elapsed < repairEnd ? 1 : 2;
    const start = [0, scanEnd, repairEnd][index];
    const end = [scanEnd, repairEnd, ticketEnd][index];
    const phase = phases[index], progress = (elapsed - start) / (end - start);
    const alarm = time - alarmAt;
    updateTicket(index);
    bench.animate(time, phase, progress, alarm);
    patient.animate(time, phase, progress, ticket);
    crew.forEach((lutin, i) => {
      if (lutin.group.visible) lutin.animate(time + i * .45, phase, progress);
    });
    crowd.animate(time, phase, alarm);
    torchTip.getWorldPosition(torchPosition);
    const particlePhase = phase === 'repair' && !crew[1].group.visible ? 'scan' : phase;
    particles.animate(time, particlePhase, progress, occupants && alarm < 5 ? alarm : -1, torchPosition);
    renderer.render(scene, camera);
    bubbles.draw(camera, time, frame.clientWidth, frame.clientHeight);
    if (!paused) requestDraw();
  }
  function requestDraw() {
    if (!scheduled && visible && !document.hidden && !failed) scheduled = requestAnimationFrame(render);
  }
  function resize() {
    renderer.setSize(frame.clientWidth, frame.clientHeight, false);
    updateCamera();
    requestDraw();
  }
  canvas.addEventListener('webglcontextlost', event => {
    event.preventDefault();
    failed = true;
    setSceneInteractive(roster, false);
  });
  canvas.addEventListener('webglcontextrestored', () => {
    failed = false;
    lastTime = null;
    setSceneInteractive(roster, true);
    resize();
  });
  new ResizeObserver(resize).observe(frame);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    lastTime = null;
    requestDraw();
  }).observe(frame);
  document.addEventListener('visibilitychange', () => { lastTime = null; requestDraw(); });
  roster.subscribe(({suppliers}) => {
    occupants = suppliers.length;
    cast.forEach((actor, index) => { actor.group.visible = index < occupants; });
    if (!occupants) elapsed = 0;
    bubbles.setSuppliers(suppliers, cast);
    updateCamera();
    requestDraw();
  });
  resize();
  setPaused(paused);
  cancelAnimationFrame(scheduled);
  setSceneInteractive(roster, true);
  render(performance.now());
}

function setSceneInteractive(roster, interactive) {
  roster.setInteractive(interactive);
  frame.querySelector('.scene-poster').hidden = interactive;
  const canvas = frame.querySelector('canvas');
  if (canvas) canvas.hidden = !interactive;
  const fallbackNote = $('fallback-note');
  if (fallbackNote) fallbackNote.hidden = interactive;
  for (const id of ['bid-layer', 'view-tools', 'next-agent', 'bell-section']) {
    const element = $(id);
    if (element) element.hidden = !interactive;
  }
}

if (frame) {
  const roster = connectRoster();
  try { launch(roster); }
  catch (error) {
    console.warn('Workshop 3D preview unavailable.', error);
    setSceneInteractive(roster, false);
  }
}
