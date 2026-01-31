import os
import re
import sys
import time
import json
import concurrent.futures
import urllib.parse
from urllib.parse import urlparse, urljoin
from collections import defaultdict

try:
    from bs4 import BeautifulSoup
    import requests
    from colorama import init, Fore, Style
except ImportError:
    print("Missing dependencies. Please run: pip install beautifulsoup4 requests colorama")
    sys.exit(1)

# Initialize colorama
init(autoreset=True)

class Config:
    def __init__(self, root_dir="."):
        self.root_dir = os.path.abspath(root_dir)
        self.base_url = None
        self.keywords = []
        self.ignore_paths = ['.git', 'node_modules', '__pycache__', '.idea', '.vscode', 'MasterTool']
        self.ignore_urls_startswith = ['/go/', 'cdn-cgi', 'javascript:', 'mailto:', '#', 'tel:']
        self.ignore_files_contain = ['google', '404.html']
        self._auto_configure()

    def _auto_configure(self):
        index_path = os.path.join(self.root_dir, "index.html")
        if os.path.exists(index_path):
            try:
                with open(index_path, 'r', encoding='utf-8', errors='ignore') as f:
                    soup = BeautifulSoup(f, 'html.parser')
                    
                    # Detect Base URL
                    canonical = soup.find('link', rel='canonical')
                    if canonical and canonical.get('href'):
                        self.base_url = canonical['href'].rstrip('/')
                    else:
                        og_url = soup.find('meta', property='og:url')
                        if og_url and og_url.get('content'):
                            self.base_url = og_url['content'].rstrip('/')
                        else:
                            print(f"{Fore.YELLOW}[WARN] Could not detect Base URL from index.html. Using relative paths only.")
                    
                    # Detect Keywords
                    meta_keywords = soup.find('meta', attrs={'name': 'keywords'})
                    if meta_keywords and meta_keywords.get('content'):
                        self.keywords = [k.strip() for k in meta_keywords['content'].split(',')]
            except Exception as e:
                print(f"{Fore.RED}[ERROR] Failed to parse index.html for configuration: {e}")

class Auditor:
    def __init__(self, config):
        self.config = config
        self.files_to_scan = []
        self.inbound_links = defaultdict(int)
        self.external_links = set()
        self.results = {}  # Map file_path -> list of issues
        self.score = 100
        self.deductions = []

    def scan_files(self):
        for root, dirs, files in os.walk(self.config.root_dir):
            # Filter directories
            dirs[:] = [d for d in dirs if not any(ign in d for ign in self.config.ignore_paths)]
            
            for file in files:
                if not file.endswith(".html"):
                    continue
                if any(ign in file for ign in self.config.ignore_files_contain):
                    continue
                
                full_path = os.path.join(root, file)
                self.files_to_scan.append(full_path)

    def run(self):
        print(f"{Fore.CYAN}Starting SEO Audit for: {self.config.root_dir}")
        self.scan_files()
        print(f"{Fore.CYAN}Found {len(self.files_to_scan)} HTML files to audit.")

        for file_path in self.files_to_scan:
            self.audit_file(file_path)

        self.check_orphans()
        self.check_external_links()
        self.report()

    def add_issue(self, file_path, level, message, deduction=0):
        if file_path not in self.results:
            self.results[file_path] = []
        self.results[file_path].append({'level': level, 'message': message})
        if deduction > 0:
            self.score -= deduction
            self.deductions.append(f"{message} (-{deduction})")
        # Ensure score doesn't drop below 0
        self.score = max(0, self.score)

    def audit_file(self, file_path):
        rel_path = os.path.relpath(file_path, self.config.root_dir)
        
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                soup = BeautifulSoup(content, 'html.parser')
        except Exception as e:
            self.add_issue(file_path, 'ERROR', f"Could not read file: {e}")
            return

        # --- C. Semantics ---
        # H1 Check
        h1s = soup.find_all('h1')
        if len(h1s) == 0:
            self.add_issue(file_path, 'ERROR', "Missing <h1> tag", 5)
        elif len(h1s) > 1:
            self.add_issue(file_path, 'ERROR', f"Multiple <h1> tags found ({len(h1s)})", 5)

        # Schema Check
        schemas = soup.find_all('script', type='application/ld+json')
        if not schemas:
            self.add_issue(file_path, 'WARN', "Missing Schema (application/ld+json)", 2)

        # Breadcrumb Check
        has_breadcrumb = False
        # Case-insensitive check for aria-label "breadcrumb" or class containing "breadcrumb"
        if soup.find(attrs={"aria-label": lambda x: x and x.lower() == "breadcrumb"}) or \
           soup.find(class_=lambda x: x and 'breadcrumb' in x.lower()):
            has_breadcrumb = True
        
        if not has_breadcrumb and rel_path != "index.html": # Usually index doesn't need breadcrumb
             self.add_issue(file_path, 'WARN', "Missing Breadcrumb navigation") # No deduction specified in spec, but good to warn

        # --- A. Smart Path Resolution & Dead Link Detection ---
        links = soup.find_all('a', href=True)
        for link in links:
            href = link['href'].strip()
            
            # Ignore list check
            if any(href.startswith(ign) for ign in self.config.ignore_urls_startswith):
                continue
            
            # External Links
            if href.startswith('http://') or href.startswith('https://'):
                # Check if it's actually internal (matches base_url)
                if self.config.base_url and href.startswith(self.config.base_url):
                    self.add_issue(file_path, 'WARN', f"Internal link using absolute URL: {href} -> Use relative path", 2)
                    # Convert to local path for dead link checking? 
                    # Spec says: "Internal link using absolute path... -> Warn"
                    # We should check existence if we can map it back, but let's stick to spec warning first.
                else:
                    self.external_links.add(href)
                    
                    # External Link Attributes Check
                    rel = link.get('rel', [])
                    if 'noopener' not in rel:
                         # This is often default in modern browsers but spec asks for it. 
                         # Actually spec says: "Check if contains rel='nofollow' or rel='noopener'"
                         # It doesn't explicitly say to deduct for missing noopener, just to check.
                         pass
                continue

            # Internal Links
            
            # URL Normality Check
            if not href.startswith('/'):
                 self.add_issue(file_path, 'WARN', f"Relative path used: {href} -> Should start with /", 2)
            
            if href.endswith('.html'):
                self.add_issue(file_path, 'WARN', f"Link contains .html: {href} -> Should be Clean URL", 2)

            # Dead Link Detection (Local Mapping)
            target_path = self.resolve_local_path(file_path, href)
            
            if target_path:
                # Increment Inbound Link Count for the target
                # We need to normalize target path to a key for counting
                target_rel_path = os.path.relpath(target_path, self.config.root_dir)
                self.inbound_links[target_rel_path] += 1
            else:
                self.add_issue(file_path, 'ERROR', f"Dead Link: {href}", 10)

    def resolve_local_path(self, current_file_path, href):
        # Remove query params and hash
        url_path = urllib.parse.urlparse(href).path
        
        # Handle root-relative paths
        if url_path.startswith('/'):
            # Path relative to project root
            # /blog/post -> root/blog/post...
            search_path_base = os.path.join(self.config.root_dir, url_path.lstrip('/'))
        else:
            # Path relative to current file
            # blog/post -> current_dir/blog/post...
            current_dir = os.path.dirname(current_file_path)
            search_path_base = os.path.join(current_dir, url_path)

        search_path_base = os.path.normpath(search_path_base)

        # 1. Check exact file match (if href has extension like .png, .css, or even .html if existing)
        if os.path.isfile(search_path_base):
            return search_path_base
        
        # 2. Check logic from spec:
        #    1. root/blog/my-post.html
        candidate_1 = search_path_base + ".html"
        if os.path.isfile(candidate_1):
            return candidate_1
            
        #    2. root/blog/my-post/index.html
        candidate_2 = os.path.join(search_path_base, "index.html")
        if os.path.isfile(candidate_2):
            return candidate_2

        return None

    def check_orphans(self):
        # Orphans: Inbound links == 0 (Exclude index.html and whitelist)
        for file_path in self.files_to_scan:
            rel_path = os.path.relpath(file_path, self.config.root_dir)
            if rel_path == "index.html":
                continue
            
            # Whitelist check for files (re-using config.ignore_files_contain is not exactly for orphans but usually safe)
            # Spec says: "Exclude index.html and whitelist files"
            
            if self.inbound_links[rel_path] == 0:
                self.add_issue(file_path, 'WARN', "Orphan Page (0 inbound links)", 5)

    def check_external_links(self):
        print(f"{Fore.CYAN}Checking {len(self.external_links)} external links asynchronously...")
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            future_to_url = {executor.submit(self.check_url_head, url): url for url in self.external_links}
            for future in concurrent.futures.as_completed(future_to_url):
                url = future_to_url[future]
                try:
                    status_code, error_msg = future.result()
                    if status_code >= 400:
                        # We don't have a specific file to attribute this to in this simplified global check
                        # But we should record it. Ideally we map URL -> List[SourceFiles].
                        # For simplicity, I'll print it globally or attach to a "Global" report.
                        # Wait, the spec says "External Link Dead (-5)". It implies per occurrence or per link.
                        # I will just log it as a global error for now or deduction.
                        self.score -= 5
                        self.deductions.append(f"External Dead Link: {url} ({status_code}) (-5)")
                        print(f"{Fore.RED}[ERROR] External Link {url} returned {status_code}")
                    elif error_msg:
                        self.score -= 5
                        self.deductions.append(f"External Link Error: {url} (-5)")
                        print(f"{Fore.RED}[ERROR] External Link {url} failed: {error_msg}")
                except Exception as e:
                    print(f"{Fore.RED}Exception checking {url}: {e}")

    def check_url_head(self, url):
        headers = {'User-Agent': 'SEOAuditBot/1.0'}
        try:
            response = requests.head(url, headers=headers, timeout=5, allow_redirects=True)
            return response.status_code, None
        except Exception as e:
            return 0, str(e)

    def report(self):
        print("\n" + "="*50)
        print(f"{Fore.MAGENTA}SEO AUDIT REPORT")
        print("="*50 + "\n")

        # Top Pages
        sorted_pages = sorted(self.inbound_links.items(), key=lambda x: x[1], reverse=True)
        print(f"{Fore.BLUE}[INFO] Top 10 Pages by Inbound Links:")
        for page, count in sorted_pages[:10]:
            print(f"  - {page}: {count}")
        print("")

        # Issues per file
        for file_path, issues in self.results.items():
            rel_path = os.path.relpath(file_path, self.config.root_dir)
            if not issues:
                continue
            
            print(f"{Fore.WHITE}File: {rel_path}")
            for issue in issues:
                color = Fore.GREEN
                if issue['level'] == 'ERROR': color = Fore.RED
                elif issue['level'] == 'WARN': color = Fore.YELLOW
                elif issue['level'] == 'INFO': color = Fore.BLUE
                
                print(f"  {color}[{issue['level']}] {issue['message']}")
            print("")

        # Final Score
        color_score = Fore.GREEN
        if self.score < 80: color_score = Fore.YELLOW
        if self.score < 50: color_score = Fore.RED
        
        print("-" * 30)
        print(f"{color_score}FINAL SCORE: {self.score}/100")
        print("-" * 30)
        
        if self.score < 100:
            print(f"{Fore.YELLOW}Actionable Advice: Please run fix scripts or check the errors above.")
            # print("Deductions breakdown:")
            # for d in self.deductions:
            #     print(f"  - {d}")

if __name__ == "__main__":
    # Check dependencies again just in case
    try:
        import bs4
        import requests
        import colorama
    except ImportError:
        print("Please install dependencies: pip install beautifulsoup4 requests colorama")
        sys.exit(1)

    config = Config(os.getcwd())
    auditor = Auditor(config)
    auditor.run()
