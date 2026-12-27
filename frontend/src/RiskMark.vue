<template>
	<!-- Shape as well as colour, so risk does not depend on colour vision. -->
	<svg class="risk" :class="`risk--${level}`" viewBox="0 0 16 16" role="img" :aria-label="RISK_LABELS[level]">
		<title>{{ RISK_LABELS[level] }}</title>
		<path :d="SHAPES[level]" />
	</svg>
</template>

<script setup>
import { computed } from 'vue';
import { RISK_LABELS, riskLevel } from './format.js';
import { SHAPES } from './shapes.js';

const props = defineProps({ risk: { type: Number, default: null } });
const level = computed(() => riskLevel(props.risk));
</script>
