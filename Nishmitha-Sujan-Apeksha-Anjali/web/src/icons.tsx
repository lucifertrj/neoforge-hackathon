import {useId} from "react";
const Icon = ({ d }: { d: string }) => (
  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="square" aria-hidden="true"><path d={d} /></svg>
);
export const ArrowRight = () => <Icon d="M4 12h15M13 6l6 6-6 6" />;
export const ArrowLeft = () => <Icon d="M20 12H5M11 6l-6 6 6 6" />;
export const Close = () => <Icon d="M6 6l12 12M18 6L6 18" />;
export const Out = () => <Icon d="M10 5H5v14h14v-5M14 5h5v5M19 5l-8 8" />;
export const Down = () => <Icon d="M6 9l6 6 6-6" />;
export const Clock = () => <Icon d="M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" />;
export const Sun = () => <Icon d="M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M4 12H2M22 12h-2M5 5l1.4 1.4M17.6 17.6L19 19M19 5l-1.4 1.4M6.4 17.6L5 19" />;
export const Moon = () => <Icon d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z" />;
export function Wordmark(){
  const id=useId();
  const paint=(name:string)=>"url(#"+id+name+")";
  return <svg className="citefold-logo" viewBox="405 549 1877 446" role="img" aria-label="Citefold">
    <defs>
      <linearGradient id={id+"paper"} x2="1" y2=".6">
        <stop stopColor="#fff"/><stop offset=".5" stopColor="#a5a8af"/><stop offset="1" stopColor="#fff"/>
      </linearGradient>
      <linearGradient id={id+"cover"} x2=".85" y2=".5">
        <stop stopColor="#ff924e"/><stop offset=".54" stopColor="#ff5316"/><stop offset="1" stopColor="#ff7835"/>
      </linearGradient>
      <linearGradient id={id+"fold"} x2=".2" y2="1">
        <stop stopColor="#ff7733"/><stop offset=".52" stopColor="#ff4710"/><stop offset="1" stopColor="#ff7628"/>
      </linearGradient>
      <linearGradient id={id+"shade"} x2=".7" y2="1">
        <stop stopColor="#160000" stopOpacity=".46"/><stop offset="1" stopColor="#160000" stopOpacity="0"/>
      </linearGradient>
      <path id={id+"quote"} d="M556 628Q513 622 513 672V710L556 725V680L535 672Q535 644 556 647Z"/>
    </defs>
    <path fill={paint("fold")} d="M407 626Q546 651 661 699Q785 650 914 626V916Q765 916 661 955Q561 916 407 916Z"/>
    <path fill="#9d2307" opacity=".52" d="M418 628L436 898Q554 900 661 954Q774 900 885 898L903 628Z"/>
    <path fill={paint("paper")} d="M441 589Q575 619 661 682Q756 618 880 590V880Q752 887 661 954Q578 888 441 880Z"/>
    <path fill={paint("fold")} d="M705 884H756V993L730 973L705 993Z"/>
    <path fill="#27151a" opacity=".2" d="M454 593L474 865Q583 887 661 954Q737 885 847 865L866 594L661 705Z"/>
    <path fill={paint("cover")} d="M475 551Q584 576 661 650Q737 577 846 551V845Q740 869 661 954Q587 875 475 846Z"/>
    <path fill="#c32405" opacity=".33" d="M475 846L661 650V954Q587 875 475 846Z"/>
    <path fill="#fff" opacity=".1" d="M661 954L846 551V845Q740 869 661 954Z"/>
    <g fill="#fffef8">
      <use href={"#"+id+"quote"}/><use href={"#"+id+"quote"} x="58" y="23"/>
      <path d="M708 753L751 738V782Q751 829 710 844V825Q729 816 728 792L708 799ZM767 734L809 719V763Q809 810 768 825V806Q787 797 786 773L767 780Z"/>
    </g>
    <path fill="currentColor" d="M1189 706L1159 728L1128 696H1086L1052 730V782L1086 817H1128L1159 785L1189 806L1145 850H1068L1017 798V715L1069 663H1145ZM1215 663H1250V850H1215ZM1275 663H1422V696H1366V850H1331V696H1275ZM1448 696L1481 663H1579V696H1482V739H1561V771H1482V817H1579V850H1481L1448 817Z"/>
    <path fill={paint("fold")} fillRule="evenodd" d="M1610 696L1643 663H1738V696H1644V744H1720V776H1644V850H1610ZM1753 715L1806 663H1885L1937 715V798L1885 850H1806L1753 798ZM1788 730V782L1823 817H1868L1902 782V730L1867 695H1823ZM1969 663H2002V816H2093V850H2002L1969 816ZM2117 663H2186A93.5 93.5 0 0 1 2186 850H2117ZM2151 696V816H2185A60 60 0 0 0 2185 696Z"/>
    <path fill={paint("shade")} d="M1086 696L1119 663H1145L1178 696ZM1017 746L1052 782V817L1017 782ZM1095 850L1128 817H1086ZM1215 698L1250 663V698ZM1331 696L1366 663V696ZM1448 696H1482V739L1448 771ZM1482 663L1515 696H1482ZM1448 817H1482V850ZM1610 696H1644V744L1610 776ZM1644 663L1677 696H1644ZM1753 747L1788 782V817L1753 782ZM1823 695L1855 663H1885L1917 695ZM1902 730L1937 765V798L1902 782ZM1834 850L1868 817H1901L1885 850ZM1969 816H2002V850ZM2117 696H2151V816L2117 850ZM2186 696Q2242 702 2244 756Q2242 818 2195 850Q2272 829 2279 766Q2265 696 2186 696Z"/>
    <path fill="#fff" opacity=".3" d="M1215 663H1250L1215 698ZM1448 696L1481 663V696ZM1610 696L1643 663V696ZM1969 816H2002V850Z"/>
  </svg>;
}
