<template>
	<section class="map" aria-label="Map of edits">
		<div ref="element" class="map__canvas"></div>
		<p v-if="selected && selected.lat === null" class="map__note" role="status">
			<bdi>{{ selected.label || selected.item }}</bdi> has no location on Wikidata, so it can’t be shown on the map.
		</p>
		<ul class="map__legend" aria-label="Chance of being reverted">
			<li><risk-mark :risk="0.9" /> High</li>
			<li><risk-mark :risk="0.6" /> Medium</li>
			<li><risk-mark :risk="0.1" /> Low</li>
			<li><risk-mark /> Not scored</li>
		</ul>
	</section>
</template>

<script setup>
import L from 'leaflet';
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import RiskMark from './RiskMark.vue';
import { riskLevel } from './format.js';
import { SHAPES } from './shapes.js';

const props = defineProps({
	edits: { type: Array, required: true },
	selected: { type: Object, default: null },
});
const emit = defineEmits(['select']);

const element = ref(null);
const markers = new Map(); // rev_id -> { marker, look }
let map;
let resize;
let clickedMarker = false;

// Close enough to recognise the place, while still showing the region around it.
const PLACE_ZOOM = 6;

function icon(edit, isSelected) {
	const level = riskLevel(edit.risk);
	const size = isSelected ? 28 : 16;
	return L.divIcon({
		className: `marker${isSelected ? ' marker--selected' : ''}`,
		iconSize: [size, size],
		// Only fixed text goes in here, never anything from Wikidata.
		html: `<svg class="risk risk--${level}" viewBox="0 0 16 16"><path d="${SHAPES[level]}"/></svg>`,
	});
}

function draw() {
	if (!map) return;
	const chosen = props.selected?.lat != null ? [props.selected] : [];
	const wanted = new Map([...props.edits, ...chosen].map((e) => [e.rev_id, e]));
	for (const [id, { marker }] of markers) {
		if (!wanted.has(id)) {
			marker.remove();
			markers.delete(id);
		}
	}
	for (const [id, edit] of wanted) {
		const isSelected = id === props.selected?.rev_id;
		const look = `${riskLevel(edit.risk)} ${isSelected} ${edit.lat} ${edit.lon}`;
		const known = markers.get(id);
		if (known?.look === look) continue;
		known?.marker.remove();
		const name = edit.label || edit.item;
		const marker = L.marker([edit.lat, edit.lon], {
			icon: icon(edit, isSelected), title: name, alt: name, zIndexOffset: isSelected ? 1000 : 0,
		}).addTo(map).on('click', () => {
			clickedMarker = true;
			emit('select', edit);
		});
		markers.set(id, { marker, look });
	}
}

onMounted(() => {
	map = L.map(element.value, { worldCopyJump: true, minZoom: 1 }).setView([20, 10], 2);
	// These tiles are used on purpose: they show no country boundaries.
	L.tileLayer('https://tile.openstreetmap.bzh/ca/{z}/{x}/{y}.png', {
		maxZoom: 19,
		attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, '
			+ 'tiles by <a href="https://www.openstreetmap.bzh/">OpenStreetMap.bzh</a>',
	}).addTo(map);
	resize = new ResizeObserver(() => map.invalidateSize());
	resize.observe(element.value);
	draw();
});
onBeforeUnmount(() => { resize?.disconnect(); map?.remove(); });

watch(() => [props.edits, props.selected], draw);

/** Go to the selected edit, unless it was picked on the map and is already in view. */
function showSelected() {
	const edit = props.selected;
	const fromMap = clickedMarker;
	clickedMarker = false;
	if (edit?.lat == null) return;
	// Opening the details panel makes the map narrower; measure it before centring.
	map.invalidateSize({ pan: false });
	const place = [edit.lat, edit.lon];
	if (fromMap && map.getBounds().contains(place)) return;
	const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
	map.flyTo(place, Math.max(map.getZoom(), PLACE_ZOOM), { animate: !calm, duration: 0.8 });
}

// Also runs when a location arrives later for the edit that is already open.
watch(() => [props.selected?.rev_id, props.selected?.lat], showSelected, { flush: 'post' });
</script>
