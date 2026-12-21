"""Verify actual-template fidelity and the single-image profile output."""
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
SPEC = importlib.util.spec_from_file_location('exact_profile_under_test', PROJECT / 'today.py')
today = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(today)
NS = '{http://www.w3.org/2000/svg}'


def snapshot():
    return {'username': 'AimanRosman', 'public_repositories': 16,
            'public_original_repo_stars': 4, 'followers': 10,
            'account_since': '2024', 'updated_utc': '2026-10-22',
            'authored_commits': 125, 'contributed_repositories': 14,
            'additions': 20000, 'deletions': 5000, 'net_lines': 15000}


class ActualTemplateTests(unittest.TestCase):
    def test_upstream_dimensions_fonts_palettes_and_row_positions_are_preserved(self):
        for theme in ('light', 'dark'):
            with self.subTest(theme=theme):
                original = ET.parse(PROJECT / 'templates' / f'{theme}_mode.svg').getroot()
                rendered = ET.fromstring(today.render_svg(snapshot(), theme))
                for key, value in original.attrib.items():
                    self.assertEqual(rendered.attrib[key], value)
                self.assertEqual(rendered.find(NS + 'style').text, original.find(NS + 'style').text)
                self.assertEqual(rendered.find(NS + 'rect').attrib, original.find(NS + 'rect').attrib)
                art, rows = rendered.findall(NS + 'text')
                self.assertEqual(art.attrib, original.findall(NS + 'text')[0].attrib)
                portrait = json.loads((PROJECT / 'assets/portrait-ascii.json').read_text(encoding='utf-8'))
                self.assertEqual(len(art), portrait['row_count'])
                self.assertEqual([line.attrib['y'] for line in art], [f'{portrait["baseline_y"] + index * portrait["line_height"]:.6f}' for index in range(portrait['row_count'])])
                for line in art:
                    self.assertGreaterEqual(float(line.attrib['y']) - float(line.attrib['font-size']), 0)
                    self.assertLessEqual(float(line.attrib['y']), 515)
                    self.assertLessEqual(float(line.attrib['x']) + float(line.attrib['textLength']), 375)
                self.assertEqual(rows.attrib, original.findall(NS + 'text')[1].attrib)
                y_values = {element.attrib.get('y') for element in rows}
                self.assertTrue({'30', '50', '70', '90', '110', '150', '170', '190', '230', '250', '310', '330', '350', '370', '390', '450', '470', '490', '510'}.issubset(y_values))

    def test_only_supplied_identity_and_actual_portrait_reach_the_output(self):
        portrait = json.loads((PROJECT / 'assets/portrait-ascii.json').read_text(encoding='utf-8'))
        profile = json.loads((PROJECT / 'assets/profile.json').read_text(encoding='utf-8'))
        for theme in ('light', 'dark'):
            root = ET.fromstring(today.render_svg(snapshot(), theme))
            content = ''.join(root.itertext())
            for expected in ('aiman@rosman', profile['role'], 'Mandarin, English, Malay'):
                self.assertIn(expected, content)
            for stale in ('Andrew Grant', 'andrew@grant', 'TTM Technologies', 'Minecraft Modding', 'CAMERA INPUT', 'PUBLIC / AI + IOT'):
                self.assertNotIn(stale, content)
            self.assertEqual([element.text for element in root.findall(NS + 'text')[0]], portrait[theme + '_rows'])

    def test_profile_does_not_publish_age(self):
        profile = json.loads((PROJECT / 'assets/profile.json').read_text(encoding='utf-8'))
        self.assertNotIn('age', profile)
        for theme in ('light', 'dark'):
            with self.subTest(theme=theme):
                # A stale input must never restore the removed field.
                card = today.render_svg(snapshot(), theme, profile={**profile, 'age': 'private-value'})
                self.assertNotIn('private-value', card)
                self.assertNotIn('Uptime', card)
                self.assertNotRegex(card, r'\b\d+ years\b')

    def test_requested_full_title_and_versioned_editors_fit_the_existing_card(self):
        title = 'Artificial Intelligence & Internet of Things Manager'
        profile = json.loads((PROJECT / 'assets/profile.json').read_text(encoding='utf-8'))
        profile.update({'role': title, 'os': 'Windows 10, Kali Linux, Ubuntu',
                        'ide': 'VSCode 1.141.1, Codex 26.1021.31345'})
        for theme in ('light', 'dark'):
            root = ET.fromstring(today.render_svg(snapshot(), theme, profile=profile))
            content = ''.join(root.itertext())
            self.assertIn('Windows 10, Kali Linux, Ubuntu', content)
            self.assertIn('VSCode 1.141.1, Codex 26.1021.31345', content)
            values = [element for element in root.findall(NS + 'text')[1] if element.text == title]
            self.assertEqual(len(values), 1)
            self.assertEqual(values[0].attrib['lengthAdjust'], 'spacingAndGlyphs')
            self.assertLessEqual(float(values[0].attrib['x']) + float(values[0].attrib['textLength']), 970)

    def test_short_kernel_titles_retain_normal_dot_leaders(self):
        profile = json.loads((PROJECT / 'assets/profile.json').read_text(encoding='utf-8'))
        profile['role'] = 'AI & IoT Manager'
        root = ET.fromstring(today.render_svg(snapshot(), 'light', profile=profile))
        spans = list(root.findall(NS + 'text')[1])
        index = next(index for index, element in enumerate(spans) if element.text == 'AI & IoT Manager')
        self.assertIn('...', spans[index - 1].text)
        self.assertNotIn('textLength', spans[index].attrib)

    def test_themes_use_separate_portrait_maps_and_preserve_the_background_mask(self):
        portrait = json.loads((PROJECT / 'assets/portrait-ascii.json').read_text(encoding='utf-8'))
        self.assertGreaterEqual(portrait['columns'], 70)
        self.assertGreaterEqual(portrait['row_count'], 60)
        self.assertNotEqual(portrait['light_rows'], portrait['dark_rows'])
        # The corners outside the head remain empty under either polarity.
        for key in ('light_rows', 'dark_rows'):
            self.assertEqual(portrait[key][0][:10], ' ' * 10)
            self.assertEqual(portrait[key][0][-10:], ' ' * 10)
            self.assertGreater(len(set(''.join(portrait[key]))), 6)

    def test_missing_theme_or_geometry_cannot_silently_restore_the_old_portrait(self):
        portrait = json.loads((PROJECT / 'assets/portrait-ascii.json').read_text(encoding='utf-8'))
        del portrait['dark_rows']
        with self.assertRaisesRegex(ValueError, 'Both themed'):
            today.render_svg(snapshot(), 'dark', portrait=portrait)
        portrait = json.loads((PROJECT / 'assets/portrait-ascii.json').read_text(encoding='utf-8'))
        portrait['width'] = 390
        with self.assertRaisesRegex(ValueError, 'template bounds'):
            today.render_svg(snapshot(), 'light', portrait=portrait)

    def test_upstream_dynamic_ids_display_the_aggregate_snapshot(self):
        root = ET.fromstring(today.render_svg(snapshot(), 'light'))
        expected = {'repo_data': '16', 'contrib_data': '14', 'star_data': '4',
                    'commit_data': '125', 'follower_data': '10',
                    'loc_data': '15,000', 'loc_add': '20,000', 'loc_del': '5,000'}
        for identifier, value in expected.items():
            self.assertEqual(root.find(f".//*[@id='{identifier}']").text, value)

    def test_card_is_accessible_native_text_with_no_external_or_executable_content(self):
        for theme in ('light', 'dark'):
            root = ET.fromstring(today.render_svg(snapshot(), theme))
            for identifier in root.attrib['aria-labelledby'].split():
                self.assertIsNotNone(root.find(f".//*[@id='{identifier}']"))
            for element in root.iter():
                self.assertNotIn(element.tag, (NS + 'image', NS + 'script', NS + 'foreignObject'))
                self.assertFalse(any(key.lower().startswith('on') or key.endswith('href') for key in element.attrib))

    def test_invalid_portrait_and_overlong_fields_fail_before_publication(self):
        profile = json.loads((PROJECT / 'assets/profile.json').read_text(encoding='utf-8'))
        profile['role'] = 'A' * 200
        with self.assertRaisesRegex(ValueError, 'template width'):
            today.render_svg(snapshot(), 'light', profile=profile)
        with self.assertRaisesRegex(ValueError, 'character grid'):
            today.render_svg(snapshot(), 'light', portrait={'columns': 500, 'rows': []})

    def test_write_uses_only_two_root_svgs_and_the_aggregate_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            draft = Path(directory)
            shutil.copytree(PROJECT / 'templates', draft / 'templates')
            (draft / 'assets').mkdir()
            for name in ('profile.json', 'portrait-ascii.json'):
                shutil.copyfile(PROJECT / 'assets' / name, draft / 'assets' / name)
            with patch.object(today, 'ROOT', draft):
                today.write_assets(snapshot())
            paths = {path.relative_to(draft).as_posix() for path in draft.rglob('*') if path.is_file()}
            self.assertEqual(paths, {'templates/light_mode.svg', 'templates/dark_mode.svg',
                                     'assets/profile.json', 'assets/portrait-ascii.json',
                                     'assets/profile-data.json', 'light_mode.svg', 'dark_mode.svg'})

    def test_readme_is_only_the_same_linked_picture_structure_as_upstream(self):
        readme = (PROJECT / 'README.md').read_text(encoding='utf-8')
        self.assertEqual(len(readme.splitlines()), 6)
        self.assertEqual(readme.count('<picture>'), 1)
        self.assertEqual(readme.count('<source '), 1)
        self.assertEqual(readme.count('<img '), 1)
        for removed in ('<details>', '<summary>', '## ', 'Pac-Man', 'Featured:'):
            self.assertNotIn(removed, readme)


if __name__ == '__main__':
    unittest.main()
