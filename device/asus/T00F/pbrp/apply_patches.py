import os, re

# 1) Soong x86_device.go: atom size optimization
p = "build/soong/cc/config/x86_device.go"
s = open(p).read()
old = '"-march=atom",'
new = '"-march=atom", "-Oz", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",'
assert old in s, "march=atom not found in x86_device.go"
if new not in s:
    open(p, "w").write(s.replace(old, new, 1))

# 2) bionic/libm/Android.bp: drop -msse4.1 for x86 and compile FreeBSD C fallbacks for ceil/rint/trunc
p = "bionic/libm/Android.bp"
s = open(p).read()
i_x86 = s.index("        x86: {")
i_x64 = s.index("        x86_64: {", i_x86)
blk = s[i_x86:i_x64]
assert '"-msse4.1"' in blk, "-msse4.1 not found in bionic/libm/Android.bp x86 block"
blk = blk.replace('            cflags: ["-msse4.1"],\n', '')
if '"upstream-freebsd/lib/msun/src/s_ceil.c"' not in blk:
    blk = blk.replace(
        '                "i387/fenv.c",\n',
        '                "i387/fenv.c",\n                "upstream-freebsd/lib/msun/src/s_ceil.c",\n                "upstream-freebsd/lib/msun/src/s_ceilf.c",\n',
        1,
    )
for f in ("s_rint.c", "s_rintf.c", "s_trunc.c", "s_truncf.c"):
    blk = blk.replace(f'                "upstream-freebsd/lib/msun/src/{f}",\n', '')
open(p, "w").write(s[:i_x86] + blk + s[i_x64:])

# 3) bionic/libm/builtins.cpp: only emit __builtin_ceil/floor/rint/trunc on i386 when __SSE4_1__ is enabled
p = "bionic/libm/builtins.cpp"
s = open(p).read()
assert "defined(__i386__)" in s, "defined(__i386__) not found in bionic/libm/builtins.cpp"
s = s.replace("defined(__i386__)", "(defined(__i386__) && defined(__SSE4_1__))")
old_floor = "#if defined(__arm__) && (__ARM_ARCH < 8)"
new_floor = "#if (defined(__arm__) && (__ARM_ARCH < 8)) || (defined(__i386__) && !defined(__SSE4_1__))"
assert old_floor in s, "arm floor guard not found in bionic/libm/builtins.cpp"
s = s.replace(old_floor, new_floor, 1)
open(p, "w").write(s)

# 4) external/scudo/Android.bp: strip -msse4.2 & crc32_hw.cpp on x86 (uses BSD software checksum)
p = "external/scudo/Android.bp"
s = open(p).read()
s2 = re.sub(
    r'(x86:\s*\{[^}]*?)cflags:\s*\["-msse4\.2"\],\s*',
    r'\1',
    s,
    flags=re.S,
)
s2 = re.sub(
    r'(x86:\s*\{[^}]*?)srcs:\s*\["standalone/crc32_hw\.cpp"\],\s*',
    r'\1',
    s2,
    flags=re.S,
)
assert s2 != s, "Failed to strip -msse4.2 from external/scudo/Android.bp x86 block"
open(p, "w").write(s2)

# 5) bootable/recovery/minuitwrp/events.cpp: TW_INPUT_BLACKLIST is already quoted by vendor_pb Soong cflags
p = "bootable/recovery/minuitwrp/events.cpp"
s = open(p).read()
old_bl = "strdup(EXPAND(TW_INPUT_BLACKLIST))"
new_bl = "strdup(TW_INPUT_BLACKLIST)"
if old_bl in s:
    open(p, "w").write(s.replace(old_bl, new_bl, 1))

# 6) bootable/recovery/gui/gui.cpp: fix 2-FPS scroll/swipe stall and keep touch input drained per frame
p = "bootable/recovery/gui/gui.cpp"
s = open(p).read()
old_timer = (
    "\tdo\n"
    "\t{\n"
    "\t\tbool got_event = input_handler.processInput(input_timeout_ms); // get inputs but don't send drag notices\n"
    "\t\ttimespec curTime;\n"
    "\t\tclock_gettime(CLOCK_MONOTONIC, &curTime);\n"
    "\n"
    "\t\ttimespec diff = TWFunc::timespec_diff(lastCall, curTime);\n"
    "\n"
    "\t\t// This is really 2 or TW_FRAMERATE times per second\n"
    "\t\t// As long as we get events, increase the timeout so we can catch up with input\n"
    "\t\tlong timeout = got_event ? 500000000 : (1.0 / TW_FRAMERATE * 1000000000);\n"
    "\n"
    "\t\tif (diff.tv_sec || diff.tv_nsec > timeout)\n"
    "\t\t{\n"
    "\t\t\t// int32_t input_time = TWFunc::timespec_diff_ms(lastCall, curTime);\n"
    "\t\t\t// LOGINFO(\"loopTimer(): %u ms, count: %u\\n\", input_time, count);\n"
    "\n"
    "\t\t\tlastCall = curTime;\n"
    "\t\t\tinput_handler.handleDrag(); // send only drag notices if needed\n"
    "\t\t\treturn;\n"
    "\t\t}\n"
    "\n"
    "\t\t// We need to sleep some period time microseconds\n"
    "\t\t//unsigned int sleepTime = 33333 -(diff.tv_nsec / 1000);\n"
    "\t\t//usleep(sleepTime); // removed so we can scan for input\n"
    "\t\tinput_timeout_ms = 0;\n"
    "\t} while (1);"
)
new_timer = (
    "\tdo\n"
    "\t{\n"
    "\t\tbool got_event = input_handler.processInput(input_timeout_ms); // get inputs but don't send drag notices\n"
    "\t\ttimespec curTime;\n"
    "\t\tclock_gettime(CLOCK_MONOTONIC, &curTime);\n"
    "\n"
    "\t\ttimespec diff = TWFunc::timespec_diff(lastCall, curTime);\n"
    "\n"
    "\t\tlong timeout = (long)(1000000000LL / TW_FRAMERATE);\n"
    "\n"
    "\t\tif (diff.tv_sec || diff.tv_nsec > timeout)\n"
    "\t\t{\n"
    "\t\t\t// If rendering fell behind, drain all queued input without waiting so\n"
    "\t\t\t// the next frame uses the latest touch coordinates and stale events\n"
    "\t\t\t// cannot pile up (which made swipe/scroll feel frozen after heavy pages).\n"
    "\t\t\tif (got_event)\n"
    "\t\t\t{\n"
    "\t\t\t\twhile (input_handler.processInput(0)) { }\n"
    "\t\t\t\tclock_gettime(CLOCK_MONOTONIC, &curTime);\n"
    "\t\t\t}\n"
    "\n"
    "\t\t\tlastCall = curTime;\n"
    "\t\t\tinput_handler.handleDrag(); // send only drag notices if needed\n"
    "\t\t\treturn;\n"
    "\t\t}\n"
    "\n"
    "\t\tinput_timeout_ms = 0;\n"
    "\t} while (1);"
)
assert old_timer in s or new_timer in s, "loopTimer block not found in gui/gui.cpp"
if old_timer in s:
    open(p, "w").write(s.replace(old_timer, new_timer, 1))

# 7) bootable/recovery/minuitwrp/graphics_fbdev.cpp: single-pass SSSE3 pshufb BGRA copy (cuts VRAM/RAM bandwidth in half)
import textwrap
p = "bootable/recovery/minuitwrp/graphics_fbdev.cpp"
s = open(p).read()
old_inc = '#include <pixelflinger/pixelflinger.h>'
new_inc = '#include <pixelflinger/pixelflinger.h>\n#if defined(__SSSE3__)\n#include <tmmintrin.h>\n#endif'
assert old_inc in s, "pixelflinger include not found in graphics_fbdev.cpp"
if "tmmintrin.h" not in s:
    s = s.replace(old_inc, new_inc, 1)
old_flip = textwrap.dedent("""\
    static GRSurface* fbdev_flip(minui_backend* backend __unused) {
    #if defined(RECOVERY_BGRA)
        // In case of BGRA, do some byte swapping
        unsigned char* ucfb_vaddr = (unsigned char*)gr_draw->data;
        for (int idx = 0 ; idx < (gr_draw->height * gr_draw->row_bytes);
                idx += 4) {
            unsigned char tmp = ucfb_vaddr[idx];
            ucfb_vaddr[idx    ] = ucfb_vaddr[idx + 2];
            ucfb_vaddr[idx + 2] = tmp;
        }
    #endif
        if (double_buffered) {
            // Copy from the in-memory surface to the framebuffer.
            memcpy(gr_framebuffer[1-displayed_buffer].data, gr_draw->data,
                   gr_draw->height * gr_draw->row_bytes);
            set_displayed_framebuffer(1-displayed_buffer);
        } else {
            // Copy from the in-memory surface to the framebuffer.
            memcpy(gr_framebuffer[0].data, gr_draw->data,
                   gr_draw->height * gr_draw->row_bytes);
        }
        return gr_draw;
    }""")
new_flip = textwrap.dedent("""\
    static GRSurface* fbdev_flip(minui_backend* backend __unused) {
        uint8_t* dst = double_buffered ? gr_framebuffer[1-displayed_buffer].data : gr_framebuffer[0].data;
        const uint8_t* src = gr_draw->data;
        size_t bytes = (size_t)gr_draw->height * (size_t)gr_draw->row_bytes;
    #if defined(RECOVERY_BGRA) && defined(__SSSE3__)
        const __m128i mask = _mm_setr_epi8(2, 1, 0, 3, 6, 5, 4, 7, 10, 9, 8, 11, 14, 13, 12, 15);
        size_t i = 0;
        for (; i + 16 <= bytes; i += 16) {
            __m128i v = _mm_loadu_si128(reinterpret_cast<const __m128i*>(src + i));
            v = _mm_shuffle_epi8(v, mask);
            _mm_storeu_si128(reinterpret_cast<__m128i*>(dst + i), v);
        }
        for (; i + 4 <= bytes; i += 4) {
            dst[i] = src[i + 2];
            dst[i + 1] = src[i + 1];
            dst[i + 2] = src[i];
            dst[i + 3] = src[i + 3];
        }
    #elif defined(RECOVERY_BGRA)
        for (size_t i = 0; i + 4 <= bytes; i += 4) {
            dst[i] = src[i + 2];
            dst[i + 1] = src[i + 1];
            dst[i + 2] = src[i];
            dst[i + 3] = src[i + 3];
        }
    #else
        memcpy(dst, src, bytes);
    #endif
        if (double_buffered) {
            set_displayed_framebuffer(1-displayed_buffer);
        }
        return gr_draw;
    }""")
assert old_flip in s, "fbdev_flip block not found in graphics_fbdev.cpp"
open(p, "w").write(s.replace(old_flip, new_flip, 1))

# 8) Compile UI graphics hot-path (libminuitwrp + libpixelflinger) with -O2 instead of global -Oz
for bp, marker in (
    ("bootable/recovery/minuitwrp/Android.bp", '"-DTWRES=\\"/twres/\\""'),
    ("bootable/recovery/libpixelflinger/Android.bp", '"-fstrict-aliasing",'),
):
    s = open(bp).read()
    assert marker in s, f"{marker} not found in {bp}"
    if '"-O2"' not in s:
        open(bp, "w").write(s.replace(marker, marker + ',\n        "-O2"' if not marker.endswith(",") else marker + '\n        "-O2",', 1))

# 9) Fit 720x1280 UI & swipe slider text cleanly (prevent font overflow/overlap on T00F)
p = "bootable/recovery/gui/resources.cpp"
s = open(p).read()
assert "int dpi = 300;" in s, "int dpi = 300; not found in gui/resources.cpp"
open(p, "w").write(s.replace("int dpi = 300;", "int dpi = 245;", 1))
p = "bootable/recovery/gui/theme/portrait_hdpi/ui.xml"
s = open(p).read()
old_sl = '<font name="font_slider" filename="pb.ttf" size="40"/>'
new_sl = '<font name="font_slider" filename="pb.ttf" size="32"/>'
assert old_sl in s, "font_slider not found in portrait_hdpi/ui.xml"
open(p, "w").write(s.replace(old_sl, new_sl, 1))
# 10) Initialize tw_settings_path on non-crypto builds (PBRP only sets it in Post_Decrypt under TW_INCLUDE_CRYPTO)
p = "bootable/recovery/partitionmanager.cpp"
s = open(p).read()
old_settings = (
    'void TWPartitionManager::Setup_Settings_Storage_Partition(TWPartition* Part) {\n'
    '\tDataManager::SetValue("tw_storage_path", Part->Storage_Path);\n'
    '}'
)
new_settings = (
    'void TWPartitionManager::Setup_Settings_Storage_Partition(TWPartition* Part) {\n'
    '\tDataManager::SetValue("tw_storage_path", Part->Storage_Path);\n'
    '\tDataManager::SetValue("tw_settings_path", TW_STORAGE_PATH);\n'
    '}'
)
assert old_settings in s or new_settings in s, "Setup_Settings_Storage_Partition block not found in partitionmanager.cpp"
if old_settings in s:
    open(p, "w").write(s.replace(old_settings, new_settings, 1))

# 11) Bound the TTF string cache on all text paths and trim it to STRING_CACHE_TRUNCATE_ENTRIES
p = "bootable/recovery/minuitwrp/truetype.cpp"
s = open(p).read()
old_truncate = (
    "void twrpTruetype::gr_ttf_string_cache_truncate(TrueTypeFont *font) {\n"
    "\tStringCacheMap::iterator stringCacheItr;\n"
    "\n"
    "\tif (font->string_cache.size() == STRING_CACHE_MAX_ENTRIES) {\n"
    "\t\tStringCacheEntry *truncateEntry = nullptr;\n"
    "\t\tstringCacheItr = font->string_cache.begin();\n"
    "\t\tint deleteCtr = 0;\n"
    "\t\twhile (stringCacheItr != font->string_cache.end() || deleteCtr == (STRING_CACHE_MAX_ENTRIES - 1)) {\n"
    "\t\t\ttruncateEntry = stringCacheItr->second;\n"
    "\t\t\tgr_ttf_freeStringCache(truncateEntry->key, truncateEntry, nullptr);\n"
    "\t\t\tstringCacheItr = font->string_cache.erase(stringCacheItr);\n"
    "\t\t\tdeleteCtr++;\n"
    "\t\t}\n"
    "\t}\n"
    "}"
)
new_truncate = (
    "void twrpTruetype::gr_ttf_string_cache_truncate(TrueTypeFont *font) {\n"
    "\tStringCacheMap::iterator stringCacheItr;\n"
    "\n"
    "\tif (font->string_cache.size() >= STRING_CACHE_MAX_ENTRIES) {\n"
    "\t\twhile (font->string_cache.size() > STRING_CACHE_TRUNCATE_ENTRIES) {\n"
    "\t\t\tstringCacheItr = font->string_cache.begin();\n"
    "\t\t\tStringCacheEntry *truncateEntry = stringCacheItr->second;\n"
    "\t\t\tgr_ttf_freeStringCache(truncateEntry->key, truncateEntry, nullptr);\n"
    "\t\t\tfont->string_cache.erase(stringCacheItr);\n"
    "\t\t}\n"
    "\t}\n"
    "}"
)
assert old_truncate in s or new_truncate in s, "gr_ttf_string_cache_truncate block not found in truetype.cpp"
if old_truncate in s:
    s = s.replace(old_truncate, new_truncate, 1)
old_cache_get = (
    "\tstringCacheItr = font->string_cache.find(k);\n"
    "\tif (stringCacheItr == font->string_cache.end()) {\n"
    "\t\tres = new StringCacheEntry;"
)
new_cache_get = (
    "\tstringCacheItr = font->string_cache.find(k);\n"
    "\tif (stringCacheItr == font->string_cache.end()) {\n"
    "\t\tgr_ttf_string_cache_truncate(font);\n"
    "\t\tres = new StringCacheEntry;"
)
assert old_cache_get in s or new_cache_get in s, "gr_ttf_string_cache_get block not found in truetype.cpp"
if old_cache_get in s:
    s = s.replace(old_cache_get, new_cache_get, 1)
old_measure = (
    "\tpthread_mutex_lock(&f->mutex);\n"
    "\tgr_ttf_string_cache_truncate(f);\n"
    "\tStringCacheEntry *e = gr_ttf_string_cache_get(f, s, -1);"
)
new_measure = (
    "\tpthread_mutex_lock(&f->mutex);\n"
    "\tStringCacheEntry *e = gr_ttf_string_cache_get(f, s, -1);"
)
assert old_measure in s or new_measure in s, "gr_ttf_measureEx truncate call not found in truetype.cpp"
if old_measure in s:
    s = s.replace(old_measure, new_measure, 1)
open(p, "w").write(s)

# 12) Add the missing select_language overlay page (theme already has overlay actions pointing to it)
p = "bootable/recovery/gui/theme/common/portrait.xml"
s = open(p).read()
new_page = "\n".join([
    '\t\t<page name="select_language">',
    '\t\t\t<fill color="%semi_transparent%">',
    '\t\t\t\t<placement x="%x%" y="%y%" w="%screen_width%" h="%screen_height%"/>',
    '\t\t\t</fill>',
    '',
    '\t\t\t<fill color="%background_color%">',
    '\t\t\t\t<placement x="%indent%" y="%row5_y%" w="%content_width%" h="%dialog_height%"/>',
    '\t\t\t</fill>',
    '',
    '\t\t\t<listbox>',
    '\t\t\t\t<placement x="%col1_x_left%" y="%row5_y%" w="%content_overlay_width%" h="%partitionlist_storage_height%"/>',
    '\t\t\t\t<text>{@select_language=Select Language:}</text>',
    '\t\t\t\t<icon selected="radio_true" unselected="radio_false"/>',
    '\t\t\t\t<data name="tw_language"/>',
    '\t\t\t</listbox>',
    '',
    '\t\t\t<button style="button_third_width">',
    '\t\t\t\t<placement x="%dialog_button_x%" y="%row14_y%"/>',
    '\t\t\t\t<text>{@ok_btn=OK}</text>',
    '\t\t\t\t<actions>',
    '\t\t\t\t\t<action function="overlay"/>',
    '\t\t\t\t\t<action function="setlanguage"></action>',
    '\t\t\t\t</actions>',
    '\t\t\t</button>',
    '',
    '\t\t\t<fill color="#000000">',
    '\t\t\t\t<placement x="%x%" y="%row25_y%" w="%screen_width%" h="%navbar_height%"/>',
    '\t\t\t</fill>',
    '',
    '\t\t\t<button>',
    '\t\t\t\t<condition var1="tw_samsung_navbar" op="!=" var2="1"/>',
    '\t\t\t\t<placement x="%back_button_x%" y="%navbar_btn_y%" placement="4"/>',
    '\t\t\t\t<image resource="back"/>',
    '\t\t\t\t<condition var1="tw_busy" var2="0"/>',
    '\t\t\t\t<actions>',
    '\t\t\t\t\t<action function="overlay"/>',
    '\t\t\t\t\t<action function="key">%tw_back%</action>',
    '\t\t\t\t</actions>',
    '\t\t\t</button>',
    '',
    '\t\t\t<button>',
    '\t\t\t\t<condition var1="tw_samsung_navbar" op="=" var2="1"/>',
    '\t\t\t\t<placement x="%back_button_x%" y="%navbar_btn_y%" placement="4"/>',
    '\t\t\t\t<image resource="console"/>',
    '\t\t\t\t<condition var1="tw_busy" var2="0"/>',
    '\t\t\t\t<action function="overlay">slideout</action>',
    '\t\t\t</button>',
    '',
    '\t\t\t<button>',
    '\t\t\t\t<placement x="%center_x%" y="%navbar_btn_y%" placement="4"/>',
    '\t\t\t\t<image resource="home"/>',
    '\t\t\t\t<condition var1="tw_busy" var2="0"/>',
    '\t\t\t\t<actions>',
    '\t\t\t\t\t<action function="overlay"/>',
    '\t\t\t\t\t<action function="key">home</action>',
    '\t\t\t\t</actions>',
    '\t\t\t</button>',
    '',
    '\t\t\t<button>',
    '\t\t\t\t<condition var1="tw_samsung_navbar" op="!=" var2="1"/>',
    '\t\t\t\t<placement x="%console_button_x%" y="%navbar_btn_y%" placement="4"/>',
    '\t\t\t\t<image resource="console"/>',
    '\t\t\t\t<condition var1="tw_busy" var2="0"/>',
    '\t\t\t\t<action function="overlay">slideout</action>',
    '\t\t\t</button>',
    '',
    '\t\t\t<button>',
    '\t\t\t\t<condition var1="tw_samsung_navbar" op="=" var2="1"/>',
    '\t\t\t\t<placement x="%console_button_x%" y="%navbar_btn_y%" placement="4"/>',
    '\t\t\t\t<image resource="back"/>',
    '\t\t\t\t<condition var1="tw_busy" var2="0"/>',
    '\t\t\t\t<actions>',
    '\t\t\t\t\t<action function="overlay"/>',
    '\t\t\t\t\t<action function="key">%tw_back%</action>',
    '\t\t\t\t</actions>',
    '\t\t\t</button>',
    '',
    '\t\t\t<action>',
    '\t\t\t\t<touch key="power+voldown"/>',
    '\t\t\t\t<action function="screenshot"/>',
    '\t\t\t</action>',
    '',
    '\t\t\t<action>',
    '\t\t\t\t<touch hkey="volup"/>',
    '\t\t\t\t<action function="flashlight"/>',
    '\t\t\t</action>',
    '\t\t</page>',
])
if '<page name="select_language">' not in s:
    anchor = '\t\t<page name="copylog">\n'
    assert s.count(anchor) == 1, "copylog page anchor not unique in portrait.xml"
    s = s.replace(anchor, new_page + "\n\n" + anchor, 1)
    open(p, "w").write(s)
assert s.count('<page name="select_language">') == 1, "select_language page missing or duplicated"
assert '<data name="tw_language"/>' in s and '<action function="setlanguage"></action>' in s

# 13) Draw the slider touch icon before the label so swipe text stays readable during drag (matches TWRP upstream)
p = "bootable/recovery/gui/slider.cpp"
s = open(p).read()
old_slider = (
    "\tif (sSliderLabel) {\n"
    "\t\tret = sSliderLabel->Render();\n"
    "\t}\n"
    "\n"
    "\t// Draw the touch icon\n"
    "\tif (sTouch && sTouch->GetResource())\n"
    "\t\tgr_blit(sTouch->GetResource(), 0, 0, sTouchW, sTouchH, sCurTouchX, (mRenderY + ((mRenderH - sTouchH) / 2)));\n"
    "\n"
    "\tif (ret < 0)\t\treturn ret;"
)
new_slider = (
    "\t// Draw the touch icon\n"
    "\tif (sTouch && sTouch->GetResource())\n"
    "\t\tgr_blit(sTouch->GetResource(), 0, 0, sTouchW, sTouchH, sCurTouchX, (mRenderY + ((mRenderH - sTouchH) / 2)));\n"
    "\n"
    "\tif (sSliderLabel) {\n"
    "\t\tret = sSliderLabel->Render();\n"
    "\t\tif (ret < 0)\t\treturn ret;\n"
    "\t}"
)
assert old_slider in s or new_slider in s, "GUISlider::Render label/touch block not found in slider.cpp"
if old_slider in s:
    open(p, "w").write(s.replace(old_slider, new_slider, 1))

# 14) Drop redundant per-object Render() inside scroll/console Update() (PageManager::Render redraws it right after)
for rel in (
    "gui/listbox.cpp",
    "gui/fileselector.cpp",
    "gui/partitionlist.cpp",
    "gui/console.cpp",
    "gui/terminal.cpp",
    "gui/textbox.cpp",
):
    p = "bootable/recovery/" + rel
    s = open(p).read()
    old_upd = (
        "\tif (mUpdate) {\n"
        "\t\tmUpdate = 0;\n"
        "\t\tif (Render() == 0)\n"
        "\t\t\treturn 2;\n"
        "\t}"
    )
    new_upd = (
        "\tif (mUpdate) {\n"
        "\t\tmUpdate = 0;\n"
        "\t\treturn 2;\n"
        "\t}"
    )
    assert old_upd in s or new_upd in s, f"list Update render block not found in {rel}"
    if old_upd in s:
        open(p, "w").write(s.replace(old_upd, new_upd, 1))

# 15) Center main button icon+title groups and icon-only button icons vertically
p = "bootable/recovery/gui/button.cpp"
s = open(p).read()
old_btn_x = (
    "\tif (TextPlacement == TOP_RIGHT || TextPlacement == BOTTOM_LEFT) {\n"
    "\t\tmIconX = mRenderX + ((mRenderW - mIconW - mTextW) / 10);\n"
    "\t\tif (LText)\n"
    "\t\t\tmIconX = mRenderX + ((mRenderW - mIconW - mTextW) / 20);\n"
    "\t} else if (TextPlacement == BOTTOM_RIGHT)\n"
    "\t\tmIconX = mRenderX + ((mRenderW - mIconW - mTextW) / 2);\n"
)
new_btn_x = (
    "\tif (TextPlacement == TOP_RIGHT) {\n"
    "\t\tmIconX = mRenderX + ((mRenderW - mIconW - mTextW) / 2);\n"
    "\t} else if (TextPlacement == BOTTOM_LEFT) {\n"
    "\t\tmIconX = mRenderX + ((mRenderW - mIconW - mTextW) / 10);\n"
    "\t\tif (LText)\n"
    "\t\t\tmIconX = mRenderX + ((mRenderW - mIconW - mTextW) / 20);\n"
    "\t} else if (TextPlacement == BOTTOM_RIGHT)\n"
    "\t\tmIconX = mRenderX + ((mRenderW - mIconW - mTextW) / 2);\n"
)
assert old_btn_x in s or new_btn_x in s, "GUIButton icon X layout block not found in button.cpp"
if old_btn_x in s:
    s = s.replace(old_btn_x, new_btn_x, 1)
old_btn_y = "\tif (mIconH == 0 || mTextH == 0 || mIconH + mTextH > mRenderH)\n"
new_btn_y = "\tif (mIconH == 0 || mTextH == 0 || mTextW == 0 || mIconH + mTextH > mRenderH)\n"
assert old_btn_y in s or new_btn_y in s, "GUIButton icon Y layout condition not found in button.cpp"
if old_btn_y in s:
    s = s.replace(old_btn_y, new_btn_y, 1)
old_btn_text_y = (
    "\t\tif (TextPlacement == TOP_RIGHT) {\n"
    "\t\t\tmIconY = mRenderY + (divisor / 5);\n"
    "\t\t\tmTextY = mIconY + (mIconH > mTextH ? mIconH - mTextH : 0);\n"
    "\t\t}\n"
)
new_btn_text_y = (
    "\t\tif (TextPlacement == TOP_RIGHT) {\n"
    "\t\t\tint baseY = mRenderY + (divisor / 5);\n"
    "\t\t\tmIconY = baseY;\n"
    "\t\t\tmTextY = baseY;\n"
    "\t\t\tif (mIconH >= mTextH) {\n"
    "\t\t\t\tmTextY = baseY + ((mIconH - mTextH) / 2);\n"
    "\t\t\t} else {\n"
    "\t\t\t\tmIconY = baseY + ((mTextH - mIconH) / 2);\n"
    "\t\t\t}\n"
    "\t\t}\n"
)
assert old_btn_text_y in s or new_btn_text_y in s, "GUIButton TOP_RIGHT label alignment block not found in button.cpp"
if old_btn_text_y in s:
    s = s.replace(old_btn_text_y, new_btn_text_y, 1)
open(p, "w").write(s)

# 16) Fast SSSE3 software rendering for fills, RGBA PNG blits and A8 text
for fn in ("gr_fast.h", "gr_fast.cpp"):
    srcp = "device/asus/T00F/pbrp/" + fn
    dstp = "bootable/recovery/minuitwrp/" + fn
    assert os.path.exists(srcp), f"missing {srcp} in device tree"
    open(dstp, "wb").write(open(srcp, "rb").read())
p = "bootable/recovery/minuitwrp/Android.bp"
s = open(p).read()
old_gfx_src = '        "graphics.cpp",\n'
new_gfx_src = '        "graphics.cpp",\n        "gr_fast.cpp",\n'
assert old_gfx_src in s or new_gfx_src in s, "graphics.cpp src entry not found in minuitwrp/Android.bp"
if '"gr_fast.cpp"' not in s:
    open(p, "w").write(s.replace(old_gfx_src, new_gfx_src, 1))
p = "bootable/recovery/minuitwrp/graphics.cpp"
s = open(p).read()
if '#include "gr_fast.h"' not in s:
    old_inc = '#include "minuitwrp/truetype.hpp"\n'
    assert old_inc in s, "truetype.hpp include not found in graphics.cpp"
    s = s.replace(old_inc, old_inc + '#include "gr_fast.h"\n', 1)
old_clip = "void gr_clip(int x, int y, int w, int h)\n{\n    GGLContext *gl = gr_context;\n"
new_clip = "void gr_clip(int x, int y, int w, int h)\n{\n    GGLContext *gl = gr_context;\n    gr_fast_set_clip(x, y, w, h);\n"
assert old_clip in s, "gr_clip block not found in graphics.cpp"
s = s.replace(old_clip, new_clip, 1)
old_noclip = (
    "void gr_noclip()\n{\n    GGLContext *gl = gr_context;\n"
    "    gl->scissor(gl, 0, 0,\n"
    "                gr_draw->width - 2 * overscan_offset_x,\n"
    "                gr_draw->height - 2 * overscan_offset_y);\n"
    "    gl->disable(gl, GGL_SCISSOR_TEST);\n}"
)
new_noclip = (
    "void gr_noclip()\n{\n    GGLContext *gl = gr_context;\n"
    "    gl->scissor(gl, 0, 0,\n"
    "                gr_draw->width - 2 * overscan_offset_x,\n"
    "                gr_draw->height - 2 * overscan_offset_y);\n"
    "    gl->disable(gl, GGL_SCISSOR_TEST);\n"
    "    gr_fast_reset_clip(gr_draw->width - 2 * overscan_offset_x,\n"
    "                       gr_draw->height - 2 * overscan_offset_y);\n}"
)
assert old_noclip in s or new_noclip in s, "gr_noclip block not found in graphics.cpp"
if old_noclip in s:
    s = s.replace(old_noclip, new_noclip, 1)
old_color = "void gr_color(unsigned char r, unsigned char g, unsigned char b, unsigned char a)\n{\n    GGLContext *gl = gr_context;\n"
new_color = "void gr_color(unsigned char r, unsigned char g, unsigned char b, unsigned char a)\n{\n    GGLContext *gl = gr_context;\n    gr_fast_set_color(r, g, b, a);\n"
assert old_color in s or new_color in s, "gr_color block not found in graphics.cpp"
if old_color in s:
    s = s.replace(old_color, new_color, 1)
old_init = (
    "    gl->activeTexture(gl, 0);\n"
    "    gl->enable(gl, GGL_BLEND);\n"
    "    gl->blendFunc(gl, GGL_SRC_ALPHA, GGL_ONE_MINUS_SRC_ALPHA);\n\n"
    "    gr_flip();\n"
)
new_init = (
    "    gl->activeTexture(gl, 0);\n"
    "    gl->enable(gl, GGL_BLEND);\n"
    "    gl->blendFunc(gl, GGL_SRC_ALPHA, GGL_ONE_MINUS_SRC_ALPHA);\n\n"
    "    gr_fast_set_target(gr_draw);\n"
    "    gr_fast_reset_clip(gr_draw->width, gr_draw->height);\n\n"
    "    gr_flip();\n"
)
assert old_init in s or new_init in s, "gr_init pixelflinger setup not found in graphics.cpp"
if old_init in s:
    s = s.replace(old_init, new_init, 1)
old_fill = "void gr_fill(int x, int y, int w, int h)\n{\n    GGLContext *gl = gr_context;\n"
new_fill = "void gr_fill(int x, int y, int w, int h)\n{\n    if (gr_fast_fill(x, y, w, h))\n        return;\n\n    GGLContext *gl = gr_context;\n"
assert old_fill in s or new_fill in s, "gr_fill block not found in graphics.cpp"
if old_fill in s:
    s = s.replace(old_fill, new_fill, 1)
old_blit = "void gr_blit(gr_surface source, int sx, int sy, int w, int h, int dx, int dy)\n{\n    if (gr_context == NULL) {\n"
new_blit = "void gr_blit(gr_surface source, int sx, int sy, int w, int h, int dx, int dy)\n{\n    if (gr_fast_blit(source, sx, sy, w, h, dx, dy))\n        return;\n\n    if (gr_context == NULL) {\n"
assert old_blit in s or new_blit in s, "gr_blit block not found in graphics.cpp"
if old_blit in s:
    s = s.replace(old_blit, new_blit, 1)
open(p, "w").write(s)

p = "bootable/recovery/minuitwrp/truetype.cpp"
s = open(p).read()
old_tr_decl = "extern unsigned int gr_rotation;\n"
new_tr_decl = "extern unsigned int gr_rotation;\nextern int gr_ttf_blit_a8_fast(const void* surface, int x, int y, int max_height);\n"
assert old_tr_decl in s, "gr_rotation extern not found in truetype.cpp"
if "gr_ttf_blit_a8_fast" not in s:
    s = s.replace(old_tr_decl, new_tr_decl, 1)
old_tr_call = (
    "\t\t\tpthread_mutex_unlock(&font->mutex);\n"
    "\t\t\treturn 0;\n"
    "\t\t}\n"
    "\t}\n\n"
    "\t// Figuring out display coordinates works for gr_rotation == 0 too,\n"
)
new_tr_call = (
    "\t\t\tpthread_mutex_unlock(&font->mutex);\n"
    "\t\t\treturn 0;\n"
    "\t\t}\n"
    "\t}\n\n"
    "\tif (gr_rotation == 0 && gr_ttf_blit_a8_fast(&e->surface, x, y, y_bottom - y)) {\n"
    "\t\tpthread_mutex_unlock(&font->mutex);\n"
    "\t\treturn res;\n"
    "\t}\n\n"
    "\t// Figuring out display coordinates works for gr_rotation == 0 too,\n"
)
assert old_tr_call in s or new_tr_call in s, "gr_ttf_textExWH max_height block not found in truetype.cpp"
if old_tr_call in s:
    s = s.replace(old_tr_call, new_tr_call, 1)
open(p, "w").write(s)

# 17) Install the corrected Turkish language file
lang_src = "device/asus/T00F/pbrp/tr.xml"
lang_dst = "bootable/recovery/gui/theme/common/languages/tr.xml"
assert os.path.exists(lang_src), "device/asus/T00F/pbrp/tr.xml missing in device tree"
open(lang_dst, "wb").write(open(lang_src, "rb").read())

# 18) packages/modules/adb/daemon/usb.cpp: synchronous FunctionFS read/write for Linux 3.10 (no kernel AIO in f_fs.c)
p = "packages/modules/adb/daemon/usb.cpp"
if os.path.exists(p):
    s = open(p).read()
    old_inc_ev = "#include <sys/eventfd.h>\n"
    new_inc_ev = "#include <sys/eventfd.h>\n#include <sys/syscall.h>\n"
    assert old_inc_ev in s, "sys/eventfd.h include not found in usb.cpp"
    if "#include <sys/syscall.h>" not in s:
        s = s.replace(old_inc_ev, new_inc_ev, 1)

    old_aio_init = "        aio_context_ = ScopedAioContext::Create(kUsbReadQueueDepth + kUsbWriteQueueDepth);"
    new_aio_init = "        // Linux 3.10 f_fs.c lacks aio_read/aio_write; StartWorker uses synchronous read/write threads."
    assert old_aio_init in s or new_aio_init in s, "aio_context_ init not found in usb.cpp"
    if old_aio_init in s:
        s = s.replace(old_aio_init, new_aio_init, 1)

    old_sw = (
        "    void StartWorker() {\n"
        "        CHECK(!worker_started_);\n"
        "        worker_started_ = true;\n"
        "        worker_thread_ = std::thread([this]() {\n"
        '            adb_thread_setname("UsbFfs-worker");\n'
        '            LOG(INFO) << "UsbFfs-worker thread spawned";\n\n'
        "            for (size_t i = 0; i < kUsbReadQueueDepth; ++i) {\n"
        "                read_requests_[i] = CreateReadBlock(next_read_id_++);\n"
        "                if (!SubmitRead(&read_requests_[i])) {\n"
        "                    return;\n"
        "                }\n"
        "            }\n\n"
        "            while (!stopped_) {\n"
        "                uint64_t dummy;\n"
        "                ssize_t rc = adb_read(worker_event_fd_.get(), &dummy, sizeof(dummy));\n"
        "                if (rc == -1) {\n"
        '                    PLOG(FATAL) << "failed to read from eventfd";\n'
        "                } else if (rc == 0) {\n"
        '                    LOG(FATAL) << "hit EOF on eventfd";\n'
        "                }\n\n"
        "                ReadEvents();\n\n"
        "                std::lock_guard<std::mutex> lock(write_mutex_);\n"
        "                SubmitWrites();\n"
        "            }\n"
        "        });\n"
        "    }"
    )
    new_sw = (
        "    void StartWorker() {\n"
        "        CHECK(!worker_started_);\n"
        "        worker_started_ = true;\n"
        "        (void)next_read_id_;\n"
        "        read_thread_ = std::thread([this]() {\n"
        '            adb_thread_setname("UsbFfs-sync-read");\n'
        '            LOG(INFO) << "UsbFfs-sync-read thread spawned";\n'
        "            Block buf(kUsbReadSize);\n"
        "            while (!stopped_) {\n"
        "                ssize_t rc = syscall(SYS_read, read_fd_.get(), buf.data(), buf.size());\n"
        "                if (rc < 0) {\n"
        "                    if (errno == EINTR && !stopped_) continue;\n"
        "                    if (!stopped_) {\n"
        '                        HandleError(StringPrintf("sync read failed: %s", strerror(errno)));\n'
        "                    }\n"
        "                    break;\n"
        "                }\n"
        "                if (rc == 0) {\n"
        "                    // FunctionFS returns 0 for USB Zero-Length Packets (ZLP) after\n"
        "                    // maxpacket-aligned transfers (e.g. 1 MiB WRTE payloads), not EOF.\n"
        "                    continue;\n"
        "                }\n"
        "                connection_started_ = true;\n"
        "                IoReadBlock blk;\n"
        "                blk.payload = Block(static_cast<size_t>(rc));\n"
        "                memcpy(blk.payload.data(), buf.data(), static_cast<size_t>(rc));\n"
        "                if (!blk.payload.empty()) {\n"
        "                    if (!incoming_header_.has_value()) {\n"
        "                        if (blk.payload.size() != sizeof(amessage)) {\n"
        '                            HandleError("received packet of unexpected length while reading header");\n'
        "                            break;\n"
        "                        }\n"
        "                        amessage& msg = incoming_header_.emplace();\n"
        "                        memcpy(&msg, blk.payload.data(), sizeof(msg));\n"
        '                        LOG(DEBUG) << "USB read:" << dump_header(&msg);\n'
        "                        if (msg.command == A_CNXN) {\n"
        "                            CancelWrites();\n"
        "                        }\n"
        "                    } else {\n"
        "                        size_t bytes_left = incoming_header_->data_length - incoming_payload_.size();\n"
        "                        if (blk.payload.size() > bytes_left) {\n"
        '                            HandleError("received too many bytes while waiting for payload");\n'
        "                            break;\n"
        "                        }\n"
        "                        incoming_payload_.append(std::move(blk.payload));\n"
        "                    }\n"
        "                    if (incoming_header_->data_length == incoming_payload_.size()) {\n"
        "                        auto packet = std::make_unique<apacket>();\n"
        "                        packet->msg = *incoming_header_;\n"
        "                        packet->payload = std::move(incoming_payload_).coalesce();\n"
        "                        transport_->HandleRead(std::move(packet));\n"
        "                        incoming_header_.reset();\n"
        "                        incoming_payload_.clear();\n"
        "                    }\n"
        "                }\n"
        "            }\n"
        "        });\n"
        "        worker_thread_ = std::thread([this]() {\n"
        '            adb_thread_setname("UsbFfs-sync-write");\n'
        '            LOG(INFO) << "UsbFfs-sync-write thread spawned";\n'
        "            while (!stopped_) {\n"
        "                uint64_t dummy;\n"
        "                ssize_t rc = adb_read(worker_event_fd_.get(), &dummy, sizeof(dummy));\n"
        "                if (rc <= 0) break;\n"
        "                while (!stopped_) {\n"
        "                    std::shared_ptr<Block> payload;\n"
        "                    const char* ptr = nullptr;\n"
        "                    size_t len = 0;\n"
        "                    {\n"
        "                        std::lock_guard<std::mutex> lock(write_mutex_);\n"
        "                        if (write_requests_.empty()) break;\n"
        "                        auto& front = write_requests_.front();\n"
        "                        payload = front.payload;\n"
        "                        ptr = reinterpret_cast<const char*>(front.control.aio_buf);\n"
        "                        len = static_cast<size_t>(front.control.aio_nbytes);\n"
        "                        write_requests_.pop_front();\n"
        "                    }\n"
        "                    size_t written = 0;\n"
        "                    while (written < len && !stopped_) {\n"
        "                        ssize_t w = adb_write(write_fd_.get(), ptr + written, len - written);\n"
        "                        if (w < 0) {\n"
        "                            if (!stopped_) {\n"
        '                                HandleError(StringPrintf("sync write failed: %s", strerror(errno)));\n'
        "                            }\n"
        "                            return;\n"
        "                        }\n"
        "                        written += static_cast<size_t>(w);\n"
        "                    }\n"
        "                }\n"
        "            }\n"
        "        });\n"
        "    }"
    )
    assert old_sw in s or "UsbFfs-sync-read" in s, "StartWorker block not found in usb.cpp"
    if old_sw in s:
        s = s.replace(old_sw, new_sw, 1)

    old_stop_end = "        worker_thread_.join();\n    }"
    new_stop_end = (
        "        if (read_thread_.joinable()) {\n"
        "            pthread_t rt = read_thread_.native_handle();\n"
        "            for (int k = 0; k < 20; ++k) {\n"
        "                if (pthread_kill(rt, kInterruptionSignal) != 0) break;\n"
        "                std::this_thread::sleep_for(50ms);\n"
        "                if (pthread_kill(rt, 0) == ESRCH) break;\n"
        "            }\n"
        "            read_thread_.join();\n"
        "        }\n"
        "        worker_thread_.join();\n    }"
    )
    assert old_stop_end in s or "read_thread_.join()" in s, "StopWorker join not found in usb.cpp"
    if old_stop_end in s:
        s = s.replace(old_stop_end, new_stop_end, 1)

    old_wt = "    std::thread worker_thread_;"
    new_wt = "    std::thread worker_thread_;\n    std::thread read_thread_;"
    assert old_wt in s, "worker_thread_ field not found in usb.cpp"
    if "std::thread read_thread_;" not in s:
        s = s.replace(old_wt, new_wt, 1)
    open(p, "w").write(s)

print("Applied Atom Z2560 + 60FPS SSSE3 UI + 720p font scaling + persistence/cache/language/slider + input/render + button/graphics + fast-render/turkish + sync-adbd patches cleanly.")
