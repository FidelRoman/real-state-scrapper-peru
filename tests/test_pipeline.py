import json
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from dashboard import build_data
from departments import run_project_info_batch as batch
from projects.get_projects import parse_catalog, project_id


OLD_LINK = 'https://nexoinmobiliario.pe/proyecto/venta-de-departamento-1867-vista-verde'
NEW_LINK = 'https://nexoinmobiliario.pe/departamentos/cercado-de-lima/vista-verde-1867'


def unit(link=OLD_LINK, price='429,900'):
    return dict.fromkeys(batch.COLUMNS, '') | {
        'proyecto_link': link, 'precio': price, 'area': '61.87 m²',
        'modelo': 'Modelo Tipo 5', 'disponible': '1 unidad disponible',
    }


class CatalogTests(unittest.TestCase):
    def test_reads_complete_map_catalog_instead_of_first_page(self):
        html = ('var search_data = [{"project_id": "1"}];'
                'var search_all_data = [{"project_id": "1"}, {"project_id": "2"}];'
                'const totalProyectos = 2;')
        self.assertEqual(len(parse_catalog(html)), 2)

    def test_rejects_incomplete_catalog(self):
        with self.assertRaises(ValueError):
            parse_catalog('var search_all_data = []; const totalProyectos = 30;')

    def test_rejects_error_page(self):
        with self.assertRaises(ValueError):
            parse_catalog('<title>403</title>403 Forbidden')

    def test_legacy_and_canonical_links_have_same_identity(self):
        self.assertEqual(project_id(OLD_LINK), '1867')
        self.assertEqual(project_id(NEW_LINK + '?utm_source=test'), '1867')


class BatchTests(unittest.TestCase):
    def test_failed_project_retains_models_with_current_link(self):
        previous = {'1867': [unit()]}
        rows, fallback = batch.select_rows(NEW_LINK, [], previous)
        self.assertTrue(fallback)
        self.assertEqual(rows[0]['proyecto_link'], NEW_LINK)
        self.assertEqual(previous['1867'][0]['proyecto_link'], OLD_LINK)

    def test_new_models_replace_previous_models(self):
        rows, fallback = batch.select_rows(NEW_LINK, [unit(price='500000')], {'1867': [unit()]})
        self.assertFalse(fallback)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['precio'], '500000')

    def test_blocked_source_writes_readable_chunks_and_reports_retained_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            links = [NEW_LINK] + [f'https://nexoinmobiliario.pe/departamentos/lima/proyecto-{i}'
                                  for i in range(2000, 2100)]
            pd.DataFrame({'proyecto_link': links}).to_csv(root / 'projects_data.csv', index=False)
            pd.DataFrame([unit()]).to_csv(root / 'departments_info_new_1.csv', index=False)
            (root / 'departments_info_new_3.csv').write_text('\n')
            with patch.object(batch, 'probe', return_value=403), \
                    patch.object(batch, 'create_driver') as driver, \
                    patch('sys.stdout', new=io.StringIO()):
                batch.main(root)
            driver.assert_not_called()
            self.assertEqual(len(pd.read_csv(root / 'departments_info_new_1.csv')), 1)
            empty = pd.read_csv(root / 'departments_info_new_2.csv')
            self.assertTrue(empty.empty)
            self.assertEqual(list(empty.columns), batch.COLUMNS)
            self.assertFalse((root / 'departments_info_new_3.csv').exists())
            status = json.loads((root / 'scrape_status.json').read_text())
            self.assertEqual(status['proyectos_actualizados'], 0)
            self.assertEqual(status['proyectos_con_detalle_anterior'], 1)
            self.assertEqual(status['proyectos_sin_detalle'], 100)

    def test_no_new_or_previous_models_fails_without_replacing_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pd.DataFrame({'proyecto_link': [NEW_LINK]}).to_csv(root / 'projects_data.csv', index=False)
            target = root / 'departments_info_new_1.csv'
            target.write_text('\n')
            with patch.object(batch, 'probe', return_value=403), patch('sys.stdout', new=io.StringIO()):
                with self.assertRaises(RuntimeError):
                    batch.main(root)
            self.assertEqual(target.read_text(), '\n')
            self.assertFalse((root / 'scrape_status.json').exists())


class DashboardTests(unittest.TestCase):
    def test_empty_chunk_does_not_crash_or_discard_valid_models(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'empty.csv').write_text('\n')
            pd.DataFrame(columns=batch.COLUMNS).to_csv(root / 'header.csv', index=False)
            pd.DataFrame([unit()]).to_csv(root / 'valid.csv', index=False)
            with patch.object(build_data.glob, 'glob', return_value=[str(f) for f in root.glob('*.csv')]):
                rows = build_data.load_units()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows.iloc[0]['proyecto_link'], OLD_LINK)

    def test_all_empty_chunks_fail_instead_of_building_empty_dashboard(self):
        with tempfile.TemporaryDirectory() as directory:
            filename = Path(directory) / 'empty.csv'
            filename.write_text('\n')
            with patch.object(build_data.glob, 'glob', return_value=[str(filename)]):
                with self.assertRaises(SystemExit):
                    build_data.load_units()

    def test_catalog_merges_coordinates_by_id_and_keeps_new_projects(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'data').mkdir()
            pd.DataFrame([
                {'proyecto_link': NEW_LINK, 'latitude': '-12.2', 'longitude': '-77.2'},
                {'proyecto_link': 'https://nexoinmobiliario.pe/departamentos/lima/nuevo-9999',
                 'latitude': '-12.3', 'longitude': '-77.3'},
            ]).to_csv(root / 'data/projects_data.csv', index=False)
            old = pd.DataFrame([{'proyecto_link': OLD_LINK, 'latitude': '-12.1', 'longitude': '-77.1'}])
            with patch.object(build_data, 'ROOT', str(root)):
                result = build_data.merge_catalog(old)
            self.assertEqual(len(result), 2)
            self.assertEqual(result.iloc[0]['latitude'], '-12.1')
            self.assertEqual(result.iloc[1]['latitude'], '-12.3')


if __name__ == '__main__':
    unittest.main()
