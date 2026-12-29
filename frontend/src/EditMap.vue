<template>
	<section class="map" aria-label="Map of edits">
		<div ref="element" class="map__canvas"></div>
		<p v-if="selected && selected.lat === null" class="map__note" role="status">
			<bdi>{{ selected.label || selected.item }}</bdi> has no location on Wikidata, so it can’t be shown on the map.
		</p>
		<p v-else-if="selected?.flags.includes('coordinates-removed')" class="map__note" role="status">
			This edit removed the item’s location. The marker shows where it was.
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
import { MarkerClusterGroup } from 'leaflet.markercluster';
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import RiskMark from './RiskMark.vue';
import { RISK_LABELS, riskLevel } from './format.js';
import { SHAPES } from './shapes.js';

const props = defineProps({
	edits: { type: Array, required: true },
	selected: { type: Object, default: null },
	area: { type: String, default: '' }, // country shown, if any
});
const emit = defineEmits(['select']);

const element = ref(null);
const markers = new Map(); // rev_id -> { marker, look }
let map;
let clusters;
let areaChanged = false;
let resize;
let clickedMarker = false;

// Close enough to recognise the place, while still showing the region around it.
const PLACE_ZOOM = 6;
const WORLD = [[20, 10], 2];
const AREAS = { Q668: [[6, 68], [36, 98]] }; // corners of the view, not a border
const LEVELS = ['none', 'low', 'medium', 'high'];

/** A cluster takes the colour of its riskiest edit, so grouping never hides one. */
const worst = (cluster) => LEVELS[Math.max(
	...cluster.getAllChildMarkers().map((marker) => LEVELS.indexOf(marker.options.level)))];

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
	const gone = [];
	const added = [];
	for (const [id, { marker }] of markers) {
		if (!wanted.has(id)) {
			gone.push(marker);
			markers.delete(id);
		}
	}
	for (const [id, edit] of wanted) {
		const isSelected = id === props.selected?.rev_id;
		const look = `${riskLevel(edit.risk)} ${isSelected} ${edit.lat} ${edit.lon}`;
		const known = markers.get(id);
		if (known?.look === look) continue;
		if (known) gone.push(known.marker);
		const name = edit.label || edit.item;
		const marker = L.marker([edit.lat, edit.lon], {
			icon: icon(edit, isSelected), title: name, alt: name, zIndexOffset: isSelected ? 1000 : 0,
			level: riskLevel(edit.risk), isSelected,
		}).on('click', () => {
			clickedMarker = true;
			emit('select', edit);
		});
		markers.set(id, { marker, look });
		added.push(marker);
	}
	// The selected edit stays out of the clusters, so it can always be seen.
	const inCluster = (marker) => !marker.options.isSelected;
	clusters.removeLayers(gone.filter(inCluster));
	gone.filter((marker) => !inCluster(marker)).forEach((marker) => marker.remove());
	clusters.addLayers(added.filter(inCluster));
	added.filter((marker) => !inCluster(marker)).forEach((marker) => marker.addTo(map));
	if (areaChanged && !AREAS[props.area] && props.edits.length) {
		areaChanged = false;
		map.fitBounds(L.latLngBounds(props.edits.map((e) => [e.lat, e.lon])).pad(0.1), { maxZoom: PLACE_ZOOM });
	}
}

function showArea() {
	areaChanged = props.area !== '';
	if (AREAS[props.area]) map.fitBounds(AREAS[props.area]);
	else if (!props.area) map.setView(...WORLD);
}

onMounted(() => {
	map = L.map(element.value, { worldCopyJump: true, minZoom: 1, maxZoom: 19 }).setView(...WORLD);
	clusters = new MarkerClusterGroup({
		maxClusterRadius: 40,
		showCoverageOnHover: false,
		clusterLabel: (cluster) => `${cluster.getChildCount()} edits. Highest: ${RISK_LABELS[worst(cluster)]}`,
		iconCreateFunction: (cluster) => L.divIcon({
			className: `cluster cluster--${worst(cluster)}`,
			iconSize: [32, 32],
			html: String(cluster.getChildCount()),
		}),
	}).addTo(map);
	// These tiles are used on purpose: they show no country boundaries.
	L.tileLayer('https://tile.openstreetmap.bzh/ca/{z}/{x}/{y}.png', {
		maxZoom: 19,
		attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, '
			+ 'tiles by <a href="https://www.openstreetmap.bzh/">OpenStreetMap.bzh</a>',
	}).addTo(map);
	resize = new ResizeObserver(() => map.invalidateSize());
	resize.observe(element.value);
	if (props.area) showArea();
	draw();
});
onBeforeUnmount(() => { resize?.disconnect(); map?.remove(); });

watch(() => props.area, showArea);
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
