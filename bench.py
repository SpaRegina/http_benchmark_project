#!/usr/bin/env python3
"""
HTTP Benchmark Tool - Консольная программа для тестирования доступности серверов по HTTP протоколу
Автор: Тестовое задание
"""

import argparse
import sys
import time
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from urllib.request import urlopen, Request
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse


class HTTPBenchmark:
    """Класс для выполнения HTTP бенчмарков"""
    
    def __init__(self, hosts, count=1, workers=None):
        """
        Инициализация бенчмарка
        
        Args:
            hosts: список URL для тестирования
            count: количество запросов к каждому хосту
        """
        self.hosts = hosts
        self.count = count
        self.results = {}
        self.workers = workers if workers and workers > 0 else None
        self._lock = Lock()
        
    def validate_url(self, url):
        """
        Валидация URL
        
        Args:
            url: строка URL для проверки
            
        Returns:
            bool: True если URL валиден
        """
        # Проверка формата URL
        url_pattern = re.compile(
            r'^https?://'  # http:// или https://
            r'(?:(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,6}\.?|'  # доменное имя
            r'localhost|'  # localhost
            r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})'  # или IP
            r'(?::\d+)?'  # опциональный порт
            r'(?:/?|[/?]\S+)$', re.IGNORECASE)
        
        if not url_pattern.match(url):
            return False
            
        # Дополнительная проверка через urlparse
        try:
            result = urlparse(url)
            return all([result.scheme, result.netloc])
        except Exception:
            return False
    
    def make_request(self, url):
        """
        Выполнение HTTP запроса
        
        Args:
            url: URL для запроса
            
        Returns:
            tuple: (success: bool, response_time: float, error_message: str)
        """
        start_time = time.time()
        
        try:
            # Создание запроса с User-Agent
            req = Request(url, headers={'User-Agent': 'HTTP-Benchmark/1.0'})
            
            # Выполнение запроса
            with urlopen(req, timeout=10) as response:
                # Чтение ответа (но не сохраняем для экономии памяти)
                _ = response.read()
                response_time = time.time() - start_time
                
                # Проверка статус кода
                if 200 <= response.status < 300:
                    return True, response_time, None
                else:
                    return False, response_time, f"HTTP {response.status}"
                    
        except HTTPError as e:
            response_time = time.time() - start_time
            return False, response_time, f"HTTP {e.code}"
            
        except URLError as e:
            response_time = time.time() - start_time
            return False, response_time, f"URL Error: {str(e.reason)}"
            
        except Exception as e:
            response_time = time.time() - start_time
            return False, response_time, f"Error: {str(e)}"
    
    def run_benchmark(self):
        """Запуск бенчмарка для всех хостов"""
        
        print(f"\n{'='*80}")
        print(f"HTTP Benchmark - Тестирование {len(self.hosts)} хост(ов) с {self.count} запрос(ами) каждый")
        print(f"{'='*80}\n")
        
        for url in self.hosts:
            # Валидация URL
            if not self.validate_url(url):
                print(f"❌ Ошибка: Некорректный URL формат - {url}")
                self.results[url] = {
                    'success': 0,
                    'failed': 0,
                    'errors': self.count,
                    'times': [],
                    'error_messages': [f"Invalid URL format"]
                }
                continue
            
            print(f"Тестирование: {url}")
            
            # Инициализация результатов для хоста
            self.results[url] = {
                'success': 0,
                'failed': 0,
                'errors': 0,
                'times': [],
                'error_messages': []
            }
            
            # Параллельное выполнение запросов
            per_host_workers = min(self.count, self.workers or min(32, self.count)) or 1
            attempt_logs = []

            with ThreadPoolExecutor(max_workers=per_host_workers) as executor:
                future_to_attempt = {
                    executor.submit(self.make_request, url): attempt
                    for attempt in range(self.count)
                }

                for future in as_completed(future_to_attempt):
                    attempt = future_to_attempt[future]
                    try:
                        success, response_time, error_msg = future.result()
                    except Exception as exc:  # непредвиденная ошибка потока
                        success, response_time, error_msg = False, 0.0, f"Thread error: {exc}"

                    self._register_result(url, success, response_time, error_msg)
                    attempt_logs.append((attempt, success, response_time, error_msg))

            for attempt, success, response_time, error_msg in sorted(attempt_logs, key=lambda x: x[0]):
                attempt_number = attempt + 1
                if success:
                    print(f"  [{attempt_number}/{self.count}] ✓ Success - {response_time:.3f}s")
                else:
                    print(f"  [{attempt_number}/{self.count}] ✗ Failed - {error_msg}")

            print()

    def _register_result(self, url, success, response_time, error_msg):
        """Потокобезопасное сохранение результатов запроса"""

        with self._lock:
            stats = self.results[url]

            if success:
                stats['success'] += 1
                stats['times'].append(response_time)
            else:
                # HTTP 4xx и 5xx считаются Failed, остальное - Errors
                if error_msg and error_msg.startswith('HTTP '):
                    stats['failed'] += 1
                else:
                    stats['errors'] += 1

                if error_msg:
                    stats['error_messages'].append(error_msg)
    
    def print_statistics(self):
        """Вывод итоговой статистики"""
        
        print(f"\n{'='*80}")
        print("ИТОГОВАЯ СТАТИСТИКА")
        print(f"{'='*80}\n")
        
        # Заголовок таблицы
        header = f"{'Host':<40} {'Success':<10} {'Failed':<10} {'Errors':<10} {'Min (s)':<10} {'Max (s)':<10} {'Avg (s)':<10}"
        print(header)
        print("-" * len(header))
        
        # Данные для каждого хоста
        for url, stats in self.results.items():
            # Сокращение URL для отображения
            display_url = url if len(url) <= 37 else url[:34] + "..."
            
            success = stats['success']
            failed = stats['failed']
            errors = stats['errors']
            
            # Расчет времени
            if stats['times']:
                min_time = min(stats['times'])
                max_time = max(stats['times'])
                avg_time = sum(stats['times']) / len(stats['times'])
                
                print(f"{display_url:<40} {success:<10} {failed:<10} {errors:<10} "
                      f"{min_time:<10.3f} {max_time:<10.3f} {avg_time:<10.3f}")
            else:
                print(f"{display_url:<40} {success:<10} {failed:<10} {errors:<10} "
                      f"{'N/A':<10} {'N/A':<10} {'N/A':<10}")
        
        print()
        
        # Вывод уникальных ошибок
        all_errors = set()
        for stats in self.results.values():
            all_errors.update(stats['error_messages'])
        
        if all_errors:
            print("\nОбнаруженные ошибки:")
            for error in sorted(all_errors):
                print(f"  • {error}")
            print()


def main():
    """Главная функция программы"""
    
    # Парсинг аргументов командной строки
    parser = argparse.ArgumentParser(
        description='HTTP Benchmark Tool - Тестирование доступности HTTP серверов',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры использования:
  python bench.py -H https://ya.ru,https://google.com -C 5
  python bench.py -H https://example.com -C 10
  python bench.py -H https://ya.ru https://google.com -C 3
        """
    )
    
    parser.add_argument(
        '-H', '--hosts',
        help='Список хостов через запятую или пробел (например: https://ya.ru,https://google.com)'
    )
    
    parser.add_argument(
        '-C', '--count',
        type=int,
        default=1,
        help='Количество запросов к каждому хосту (по умолчанию: 1)'
    )
    
    # Дополнительные опции
    parser.add_argument(
        '-F', '--file',
        help='Путь до файла со списком адресов (один адрес на строку)'
    )
    
    parser.add_argument(
        '-O', '--output',
        help='Путь до файла для сохранения результатов'
    )

    parser.add_argument(
        '-W', '--workers',
        type=int,
        help='Количество потоков на хост для параллельных запросов (по умолчанию определяется автоматически)'
    )
    
    try:
        args = parser.parse_args()
    except SystemExit:
        return 1
    
    # Валидация параметра count
    if args.count <= 0:
        print("❌ Ошибка: Параметр --count должен быть положительным числом", file=sys.stderr)
        return 1
    
    # Получение списка хостов
    hosts = []
    
    # Из параметра -H
    if args.hosts:
        # Поддержка как запятой, так и пробелов
        if ',' in args.hosts:
            hosts.extend([h.strip() for h in args.hosts.split(',') if h.strip()])
        else:
            hosts.extend([h.strip() for h in args.hosts.split() if h.strip()])
    
    # Из файла -F
    if args.file:
        try:
            with open(args.file, 'r', encoding='utf-8') as f:
                file_hosts = [line.strip() for line in f if line.strip() and not line.startswith('#')]
                hosts.extend(file_hosts)
        except FileNotFoundError:
            print(f"❌ Ошибка: Файл не найден - {args.file}", file=sys.stderr)
            return 1
        except Exception as e:
            print(f"❌ Ошибка при чтении файла: {e}", file=sys.stderr)
            return 1
    
    # Проверка наличия хостов
    if not hosts:
        print("❌ Ошибка: Не указаны хосты для тестирования", file=sys.stderr)
        return 1
    
    # Удаление дубликатов
    hosts = list(dict.fromkeys(hosts))
    
    # Создание и запуск бенчмарка
    try:
        benchmark = HTTPBenchmark(hosts, args.count, args.workers)
        benchmark.run_benchmark()
        benchmark.print_statistics()
        
        # Сохранение результатов в файл
        if args.output:
            try:
                with open(args.output, 'w', encoding='utf-8') as f:
                    f.write("HTTP Benchmark Results\n")
                    f.write("=" * 80 + "\n\n")
                    
                    for url, stats in benchmark.results.items():
                        f.write(f"Host: {url}\n")
                        f.write(f"  Success: {stats['success']}\n")
                        f.write(f"  Failed: {stats['failed']}\n")
                        f.write(f"  Errors: {stats['errors']}\n")
                        
                        if stats['times']:
                            f.write(f"  Min: {min(stats['times']):.3f}s\n")
                            f.write(f"  Max: {max(stats['times']):.3f}s\n")
                            f.write(f"  Avg: {sum(stats['times'])/len(stats['times']):.3f}s\n")
                        
                        f.write("\n")
                
                print(f"✓ Результаты сохранены в файл: {args.output}")
            except Exception as e:
                print(f"⚠ Предупреждение: Не удалось сохранить результаты в файл: {e}", file=sys.stderr)
        
        return 0
        
    except KeyboardInterrupt:
        print("\n\n⚠ Прервано пользователем")
        return 130
    except Exception as e:
        print(f"\n❌ Критическая ошибка: {e}", file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
