<script setup lang="ts">
import { SERVICE_NAME } from "@/brand";

/**
 * 서비스 로고. 네모 넷은 연구동 네 곳이고, 떨어져 나간 주황 칸이 "원정"이다.
 * 크기는 글자 크기(em)를 따른다. 글자는 그림이라 화면 낭독기에는 이름을 따로 읽어 준다.
 */
</script>

<template>
  <span class="service-logo" data-testid="service-logo">
    <svg class="service-logo__mark" viewBox="4 4 60 60" aria-hidden="true">
      <path class="service-logo__blue" d="M4 12h24v24H4z" />
      <path class="service-logo__green" d="M4 40h24v24H4z" />
      <path class="service-logo__purple" d="M32 40h24v24H32z" />
      <path class="service-logo__orange" d="M40 4h24v24H40z" />
    </svg>
    <svg class="service-logo__word" viewBox="40 30 2560 960" aria-hidden="true">
      <path
        fill="currentColor"
        d="M517 284H714V370H517ZM412 97H521Q521 218 478 314Q434 410 343 480Q252 550 107 595L66 512Q191 475 267 420Q343 365 378 294Q412 224 412 140ZM109 97H477V182H109ZM74 272H450V350H74ZM698 49H803V573H698ZM208 618H803V951H208ZM700 701H311V868H700ZM1176 513H1280V714H1176ZM1578 49H1683V742H1578ZM1044 859H1705V944H1044ZM1044 675H1149V882H1044ZM925 452H1511V534H925ZM1399 584H1604V658H1399ZM1217 83Q1285 83 1335 103Q1386 123 1415 160Q1443 196 1443 244Q1443 292 1415 329Q1386 366 1335 385Q1285 405 1217 405Q1151 405 1099 385Q1048 366 1020 329Q991 292 991 244Q991 196 1020 160Q1048 123 1099 103Q1151 83 1217 83ZM1217 160Q1161 160 1126 183Q1090 205 1090 244Q1090 283 1126 305Q1161 328 1217 328Q1273 328 1308 305Q1343 283 1343 244Q1343 218 1327 199Q1311 181 1283 171Q1255 160 1217 160ZM2297 278H2489V364H2297ZM2458 49H2563V593H2458ZM2259 617Q2355 617 2423 637Q2492 658 2529 696Q2567 735 2567 790Q2567 872 2484 917Q2402 962 2259 962Q2116 962 2033 917Q1950 872 1950 790Q1950 735 1988 696Q2025 658 2094 637Q2164 617 2259 617ZM2259 697Q2194 697 2149 708Q2103 719 2079 739Q2055 759 2055 790Q2055 819 2079 840Q2103 861 2149 871Q2194 882 2259 882Q2324 882 2369 871Q2414 861 2438 840Q2463 819 2463 790Q2463 759 2438 739Q2414 719 2369 708Q2324 697 2259 697ZM2029 141H2115V207Q2115 293 2085 368Q2054 444 1997 501Q1940 559 1859 588L1806 505Q1859 486 1901 455Q1942 424 1971 384Q2000 344 2014 299Q2029 254 2029 207ZM2050 141H2135V207Q2135 263 2160 317Q2185 371 2233 414Q2281 456 2350 481L2298 563Q2219 535 2164 482Q2108 428 2079 357Q2050 285 2050 207ZM1836 110H2325V195H1836Z"
      />
    </svg>
    <span class="visually-hidden">{{ SERVICE_NAME }}</span>
  </span>
</template>

<style scoped>
.service-logo {
  display: inline-flex;
  gap: 0.35em;
  align-items: center;
  color: var(--logo-word);
}

.service-logo__mark {
  flex-shrink: 0;
  width: 1.05em;
  height: 1.05em;
}

.service-logo__word {
  flex-shrink: 0;
  width: 2.667em;
  height: 1em;
}

.service-logo__blue {
  fill: var(--logo-blue);
}

.service-logo__green {
  fill: var(--logo-green);
}

.service-logo__purple {
  fill: var(--logo-purple);
}

.service-logo__orange {
  fill: var(--logo-orange);
}
</style>
