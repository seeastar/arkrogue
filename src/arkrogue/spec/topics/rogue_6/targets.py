"""Enemy exclusions and device targets for Black Forest difficulty effects."""

ENEMY_PROFESSIONS = "warrior|sniper|tank|medic|support|caster|special|pioneer|token"

# 基础生命强化与每次入区强化的排除名单不同。
_COMMON_EXCLUSIONS = (
    "enemy_3001_upeopl|enemy_10061_cjglon|enemy_1196_msfyin|enemy_1196_msfyin_2|"
    "enemy_1198_msfshu|enemy_1198_msfshu_2|enemy_1200_msfjin|enemy_1200_msfjin_2|"
    "enemy_1202_msfzhi|enemy_1202_msfzhi_2|enemy_1204_msfhu|enemy_1204_msfhu_2|"
    "enemy_1206_msfpin|enemy_1206_msfpin_2|enemy_1208_msfji|enemy_1208_msfji_2|"
    "enemy_1210_msfden|enemy_1210_msfden_2|enemy_1211_msfsui|enemy_10059_cjgfod|"
    "enemy_10060_cjbfod|enemy_2101_dyspll"
)
BASE_HP_EXCLUSIONS = _COMMON_EXCLUSIONS + "|enemy_2121_dyspl2"
ZONE_ATK_EXCLUSIONS = _COMMON_EXCLUSIONS + "|enemy_10062_cjblon"
ZONE_HP_EXCLUSIONS = ZONE_ATK_EXCLUSIONS + "|enemy_2121_dyspl2"

LOW_GRADE_TRAPS = (
    "trap_007_ballis|trap_010_frosts|trap_011_ore|trap_054_dancdol|trap_058_gunctrl|"
    "trap_065_normbox|trap_066_rarebox|trap_068_badbox|trap_075_bgarmn|trap_076_bgarms|"
    "trap_077_rmtarmn|trap_078_rmtarms|trap_086_larva|trap_096_gflag|trap_106_smtree|"
    "trap_108_smbox|trap_109_smrbox|trap_110_smbbox|trap_134_condtr|trap_147_spblls|"
    "trap_196_cnnon|trap_212_cjbtow|trap_219_fttreant|trap_222_rgdysm|trap_223_dynbox|"
    "trap_224_dyrbox|trap_225_dysbox|trap_226_dychss|trap_232_mpgroub|trap_248_crprop|"
    "trap_757_skzbox|trap_758_skzmbx|trap_759_skzwyx|trap_760_skztzs|trap_761_skzthx|"
    "trap_762_skztxy|trap_779_skzth|trap_258_rgcssm|trap_323_shsbox|trap_321_shnbox|"
    "trap_322_shrbox|trap_253_boxnma|trap_327_shchst"
)
_TRAP_PREFIX = "trap_054_dancdol|trap_086_larva|trap_760_skztzs|trap_761_skzthx|"
_TRAP_SUFFIX = (
    "trap_075_bgarmn|"
    "trap_076_bgarms|trap_077_rmtarmn|trap_065_normbox|trap_066_rarebox|trap_108_smbox|"
    "trap_109_smrbox|trap_757_skzbox|trap_223_dynbox|trap_224_dyrbox|trap_225_dysbox|"
    "trap_219_fttreant|trap_253_boxnma|trap_323_shsbox|trap_321_shnbox|trap_322_shrbox|"
    "trap_327_shchst"
)
ZONE_TRAPS = _TRAP_PREFIX + _TRAP_SUFFIX
BASE_HP_TRAPS = _TRAP_PREFIX + "trap_480_roadblockxb|" + _TRAP_SUFFIX
