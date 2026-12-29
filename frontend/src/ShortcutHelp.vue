<template>
	<cdx-dialog v-model:open="open" title="Keyboard shortcuts" use-close-button>
		<dl class="keys">
			<template v-for="[key, text] in SHORTCUTS" :key="key">
				<dt><kbd>{{ key }}</kbd></dt>
				<dd>{{ text }}</dd>
			</template>
		</dl>
	</cdx-dialog>
</template>

<script setup>
import { CdxDialog } from '@wikimedia/codex';

const open = defineModel('open', { type: Boolean, required: true });
const SHORTCUTS = [
	['J', 'Next edit'],
	['K', 'Previous edit'],
	['O', 'Open the edit on Wikidata'],
	['H', 'Open the item’s history'],
	['U', 'Show all edits by this user'],
	['N', 'Show new edits'],
	['P', 'Pause or continue'],
	['Esc', 'Close the details'],
	['?', 'Show this list'],
];
</script>
