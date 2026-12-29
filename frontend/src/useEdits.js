import { computed, onBeforeUnmount, reactive, ref, shallowRef, watch } from 'vue';
import { fromAddress, toAddress, toApi } from './filters.js';
import { combine, updateInPlace } from './lists.js';

const LIST_LIMIT = 300;
const MAP_LIMIT = 300;
const PAGE = 100;

async function getJson(url) {
	const response = await fetch(url);
	if (!response.ok) throw new Error(`Server answered ${response.status}`);
	return response.json();
}

export function useEdits() {
	const filters = reactive(fromAddress(location.search));
	const edits = ref([]);
	const waiting = ref([]); // new edits held back so the list doesn't move while being read
	const located = ref([]);
	const hold = ref(false); // set by the list while someone is reading it
	const paused = ref(false);
	const loading = ref(true);
	const error = ref('');
	const live = ref(false);
	const more = ref(false);
	const selected = shallowRef(null);
	let source = null;
	let run = 0; // raised when filters change, so late answers to old filters are ignored
	let timer = null;
	let running = '';

	function add(incoming) {
		located.value = combine(MAP_LIMIT, located.value, incoming.filter((e) => e.lat !== null));
		const fresh = updateInPlace(waiting.value, updateInPlace(edits.value, incoming));
		const current = incoming.find((e) => e.rev_id === selected.value?.rev_id);
		if (current) selected.value = current;
		// An older edit that changed belongs further down the list, not among the new ones.
		const newest = edits.value[0]?.rev_id ?? 0;
		const arrived = fresh.filter((e) => e.rev_id > newest);
		if (!arrived.length) return;
		waiting.value = combine(LIST_LIMIT, waiting.value, arrived);
		if (!hold.value && !paused.value) showWaiting();
	}

	function showWaiting() {
		edits.value = combine(LIST_LIMIT, edits.value, waiting.value);
		waiting.value = [];
	}

	async function remove(ids) {
		const gone = new Set(ids);
		for (const list of [edits, waiting, located]) {
			if (list.value.some((e) => gone.has(e.rev_id))) {
				list.value = list.value.filter((e) => !gone.has(e.rev_id));
			}
		}
		if (gone.has(selected.value?.rev_id)) {
			// Keep it open, but show that someone has dealt with it.
			const id = selected.value.rev_id;
			const latest = await getJson(`/api/edits/${id}`).catch(() => null);
			if (latest && selected.value?.rev_id === id) selected.value = latest;
		}
	}

	async function load(thisRun, params) {
		const mapParams = new URLSearchParams(params);
		mapParams.set('located', 'true');
		mapParams.set('limit', '200');
		try {
			const [list, map] = await Promise.all([
				getJson(`/api/edits?${params}&limit=${PAGE}`),
				getJson(`/api/edits?${mapParams}`),
			]);
			if (thisRun !== run) return;
			error.value = '';
			located.value = combine(MAP_LIMIT, located.value, map.edits);
			if (loading.value) {
				edits.value = combine(LIST_LIMIT, list.edits, waiting.value);
				waiting.value = [];
				more.value = list.edits.length === PAGE;
				loading.value = false;
			} else {
				add(list.edits);
			}
		} catch (problem) {
			if (thisRun !== run) return;
			error.value = `Edits could not be loaded. ${problem.message}.`;
			loading.value = false;
		}
	}

	function start() {
		const thisRun = ++run;
		const params = toApi(filters);
		running = params.toString();
		source?.close();
		edits.value = [];
		waiting.value = [];
		located.value = [];
		loading.value = true;
		more.value = false;
		live.value = false;
		error.value = '';
		// Load after the live connection opens, and again after each reconnect, so nothing is missed.
		source = new EventSource(`/api/live?${params}`);
		source.addEventListener('ready', () => {
			live.value = true;
			load(thisRun, params);
		});
		source.addEventListener('edits', (event) => {
			const data = JSON.parse(event.data);
			add(data.edits);
			remove(data.removed);
		});
		source.onerror = () => {
			live.value = false;
			if (loading.value) load(thisRun, params);
		};
	}

	async function loadMore() {
		const thisRun = run;
		const last = edits.value.at(-1);
		if (!last) return;
		try {
			const { edits: older } = await getJson(`/api/edits?${toApi(filters)}&limit=${PAGE}&before=${last.rev_id}`);
			if (thisRun !== run) return;
			edits.value = combine(Infinity, edits.value, older);
			more.value = older.length === PAGE;
		} catch (problem) {
			error.value = `Older edits could not be loaded. ${problem.message}.`;
		}
	}

	watch(filters, () => {
		const query = toAddress(filters);
		history.replaceState(null, '', query ? `?${query}` : location.pathname);
		clearTimeout(timer);
		// Wait for typing to finish, and only reload if different edits are wanted.
		timer = setTimeout(() => { if (toApi(filters).toString() !== running) start(); }, 300);
	});
	start();
	onBeforeUnmount(() => { source?.close(); clearTimeout(timer); });

	return {
		filters, edits, located, hold, paused, loading, error, live, more, selected,
		waitingCount: computed(() => waiting.value.length), showWaiting, loadMore, retry: start,
	};
}
