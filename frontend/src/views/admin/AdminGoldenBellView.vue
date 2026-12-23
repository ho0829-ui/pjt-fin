<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";

import { firstQueryValue, parsePostId } from "@/views/S22-lounge/loungeFormat";

import AdminFrame from "./AdminFrame.vue";
import GbEventDetail from "./GbEventDetail.vue";
import GbEventForm from "./GbEventForm.vue";
import GbEventList from "./GbEventList.vue";

/** 목록·상세·만들기를 한 경로에서 `?event=`·`?new=1`로 나눠 뒤로 가기와 새로고침이 되게 한다. */
const route = useRoute();
const eventId = computed(() => parsePostId(route.query.event));
const creating = computed(() => firstQueryValue(route.query.new) === "1");
</script>

<template>
  <AdminFrame
    title="골든벨 회차"
    description="회차를 미리 만들어 두면 시작 24시간 전부터 첫 화면과 캠퍼스 지도에 알려요."
    data-testid="view-a1"
  >
    <GbEventForm v-if="creating" />
    <GbEventDetail v-else-if="eventId !== null" :key="eventId" :event-id="eventId" />
    <GbEventList v-else />
  </AdminFrame>
</template>
