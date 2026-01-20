import os
import re
import json
from bs4 import BeautifulSoup
from datetime import datetime

# Configuration
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
BLOG_DIR = os.path.join(PROJECT_ROOT, 'blog')
INDEX_PATH = os.path.join(PROJECT_ROOT, 'index.html')

def clean_link(url):
    """
    Removes .html suffix from internal links, except for index.html which becomes /.
    Keeps external links and files with other extensions as is.
    Ensures internal links start with /.
    """
    if not url:
        return url
    
    # Skip external links, anchors, and non-html files
    if url.startswith(('http:', 'https:', '#', 'mailto:', 'tel:')):
        return url
    
    # Handle root relative paths
    is_root = url.startswith('/')
    
    # Remove query string/hash for processing
    base_url = url.split('#')[0].split('?')[0]
    
    clean_url = url
    if base_url.endswith('.html'):
        # special case for index.html
        if base_url.endswith('index.html') or base_url == 'index.html':
            if base_url == '/index.html' or base_url == 'index.html': 
                clean_url = '/'
            else:
                clean_url = re.sub(r'index\.html$', '', url)
        else:
            clean_url = url.replace('.html', '')
    
    return clean_url

def normalize_favicon_path(href):
    """
    Ensures favicon paths start with /.
    """
    if not href:
        return href
    if href.startswith('http'):
        return href
    if not href.startswith('/'):
        return '/' + href
    return href

def extract_global_assets(soup):
    """
    Extracts nav, footer, and favicons from index.html soup.
    """
    # 1. Layout Components
    nav = soup.find('nav')
    footer = soup.find('footer')
    
    # Clean links in nav and footer
    for tag in [nav, footer]:
        if tag:
            for a in tag.find_all('a'):
                href = a.get('href')
                if href:
                    # Fix anchor links to be root-relative for cross-page navigation
                    if href.startswith('#'):
                        a['href'] = '/' + href
                    elif not href.startswith(('http', 'mailto', 'tel')):
                        cleaned = clean_link(href)
                        if not cleaned.startswith('/'):
                            cleaned = '/' + cleaned
                        a['href'] = cleaned
    
    # 2. Brand Assets (Favicons)
    favicons = []
    # <link rel="icon">, <link rel="shortcut icon">, <link rel="apple-touch-icon">
    icon_links = soup.find_all('link', rel=lambda x: x and ('icon' in x or 'apple-touch-icon' in x))
    
    for link in icon_links:
        # Clone the tag to avoid modifying the original soup immediately if we were preserving it (though we just read it)
        new_link = BeautifulSoup(str(link), 'html.parser').find('link')
        if new_link.get('href'):
            new_link['href'] = normalize_favicon_path(new_link['href'])
        favicons.append(new_link)
        
    return nav, footer, favicons

def get_blog_posts():
    """
    Scans blog directory and returns a list of post metadata.
    """
    posts = []
    if not os.path.exists(BLOG_DIR):
        return posts
        
    for filename in os.listdir(BLOG_DIR):
        if filename.endswith('.html') and filename != 'index.html':
            filepath = os.path.join(BLOG_DIR, filename)
            with open(filepath, 'r', encoding='utf-8') as f:
                soup = BeautifulSoup(f, 'html.parser')
                
                # Extract metadata
                title = soup.title.string if soup.title else ''
                desc_meta = soup.find('meta', attrs={'name': 'description'})
                description = desc_meta['content'] if desc_meta else ''
                
                # Try to find publication date
                date_str = ''
                # Look for schema
                schema_tag = soup.find('script', type='application/ld+json')
                if schema_tag:
                    try:
                        data = json.loads(schema_tag.string)
                        if isinstance(data, dict):
                             date_str = data.get('datePublished', '')
                    except:
                        pass
                
                # Fallback to meta or file time
                if not date_str:
                    date_str = datetime.now().strftime('%Y-%m-%d') # Default fallback
                
                # Extract Image
                image = ''
                # 1. Try og:image
                img_meta = soup.find('meta', property='og:image')
                if img_meta and img_meta.get('content'):
                    image = img_meta['content']
                
                # 2. Try Schema
                if not image and schema_tag:
                    try:
                        data = json.loads(schema_tag.string)
                        if isinstance(data, dict):
                            image = data.get('image', '')
                    except:
                        pass

                # 3. Try First Image in Body
                if not image:
                    first_img = soup.find('img')
                    if first_img and first_img.get('src'):
                        image = first_img['src']
                
                # 4. Fallback Default Image
                if not image:
                    image = "https://images.unsplash.com/photo-1614680376593-902f74cf0d41?q=80&w=800&auto=format&fit=crop"
                
                # URL
                url = f"/blog/{filename.replace('.html', '')}"
                
                posts.append({
                    'title': title,
                    'description': description,
                    'date': date_str,
                    'image': image,
                    'url': url,
                    'filename': filename,
                    'filepath': filepath
                })
    
    # Sort by date (descending) - assuming date string format is sortable (ISO)
    posts.sort(key=lambda x: x['date'], reverse=True)
    return posts

def reconstruct_head(soup, post_meta, favicons):
    """
    Rebuilds the <head> section of a blog post.
    """
    head = soup.head
    if not head:
        head = soup.new_tag('head')
        soup.insert(0, head)
    
    # Extract existing critical data before clearing
    title_text = post_meta['title']
    desc_text = post_meta['description']
    
    keywords_meta = head.find('meta', attrs={'name': 'keywords'})
    keywords_text = keywords_meta['content'] if keywords_meta else ''
    
    canonical_link = head.find('link', rel='canonical')
    canonical_href = canonical_link['href'] if canonical_link else f"https://sphezu.top{post_meta['url']}"
    
    # Existing Schema
    schema_script = head.find('script', type='application/ld+json')
    schema_content = schema_script.string if schema_script else ''

    # Clear Head
    head.clear()
    
    # --- Group A: Basic Metadata ---
    head.append(soup.new_tag('meta', charset='utf-8'))
    head.append('\n    ')
    
    viewport = soup.new_tag('meta', attrs={'name': 'viewport', 'content': 'width=device-width, initial-scale=1'})
    head.append(viewport)
    head.append('\n    ')
    
    title_tag = soup.new_tag('title')
    title_tag.string = title_text
    head.append(title_tag)
    head.append('\n    ')
    
    # --- Group B: SEO Core ---
    head.append('\n    ') # Spacer
    desc_tag = soup.new_tag('meta', attrs={'name': 'description', 'content': desc_text})
    head.append(desc_tag)
    head.append('\n    ')
    
    if keywords_text:
        kw_tag = soup.new_tag('meta', attrs={'name': 'keywords', 'content': keywords_text})
        head.append(kw_tag)
        head.append('\n    ')
    
    canon_tag = soup.new_tag('link', href=clean_link(canonical_href), rel='canonical')
    head.append(canon_tag)
    head.append('\n    ')

    # --- Group C: Indexing & Geo ---
    head.append('\n    ')
    robots_tag = soup.new_tag('meta', attrs={'name': 'robots', 'content': 'index,follow'})
    head.append(robots_tag)
    head.append('\n    ')
    
    # Hreflang
    # Assuming the current page is the zh-CN version and x-default
    hreflang_cn = soup.new_tag('link', href=clean_link(canonical_href), hreflang='zh-CN', rel='alternate')
    hreflang_def = soup.new_tag('link', href=clean_link(canonical_href), hreflang='x-default', rel='alternate')
    head.append(hreflang_cn)
    head.append('\n    ')
    head.append(hreflang_def)
    head.append('\n    ')

    # --- Group D: Branding & Resources ---
    head.append('\n    ')
    for icon in favicons:
        head.append(icon)
        head.append('\n    ')
    
    # CSS/JS
    # Tailwind
    tw_script = soup.new_tag('script', src="https://cdn.tailwindcss.com")
    head.append(tw_script)
    head.append('\n    ')
    
    # FontAwesome
    fa_link = soup.new_tag('link', href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css", rel="stylesheet")
    head.append(fa_link)
    head.append('\n    ')
    
    # Custom Styles (Preserve if any, or add default blog styles)
    # For now, let's add the basic blog styles found in the example
    style_tag = soup.new_tag('style')
    style_tag.string = """
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; background-color: #0f0f0f; color: #f1f1f1; }
    .text-sp-green { color: #1ED760; }
    .bg-sp-green { background-color: #1ED760; }
    .hover-bg-sp-green:hover { background-color: #16be55; }
    .border-sp-green { border-color: #1ED760; }
    
    .glass-card { background: rgba(255, 255, 255, 0.05); backdrop-filter: blur(10px); border: 1px solid rgba(255, 255, 255, 0.1); }
    .gradient-text { background: linear-gradient(to right, #1ED760, #1db954); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
    
    /* Article Typography */
    .article-content h2 { font-size: 1.875rem; font-weight: 700; color: #fff; margin-top: 2.5rem; margin-bottom: 1.25rem; }
    .article-content h3 { font-size: 1.5rem; font-weight: 600; color: #e5e5e5; margin-top: 2rem; margin-bottom: 1rem; }
    .article-content p { color: #d1d5db; line-height: 1.8; margin-bottom: 1.5rem; font-size: 1.05rem; }
    .article-content ul { list-style-type: disc; padding-left: 1.5rem; margin-bottom: 1.5rem; color: #d1d5db; }
    .article-content li { margin-bottom: 0.5rem; }
    .article-content a { color: #1ED760; text-decoration: underline; text-underline-offset: 4px; transition: color 0.2s; }
    .article-content a:hover { color: #16be55; }
    
    /* Sticky Sidebar */
    .sticky-sidebar { position: sticky; top: 100px; }
    """
    head.append(style_tag)
    head.append('\n    ')

    # --- Group E: Schema ---
    head.append('\n    ')
    if schema_content:
        s_tag = soup.new_tag('script', type='application/ld+json')
        s_tag.string = schema_content
        head.append(s_tag)
        head.append('\n')

def process_blog_posts(nav_html, footer_html, favicons, posts):
    """
    Iterates through posts and updates them.
    """
    # Create a set of blog slugs for link correction
    # posts have 'url': '/blog/slug'
    blog_urls = {p['url'] for p in posts}
    # Also map '/slug' to '/blog/slug' for recovery
    slug_map = {}
    for p in posts:
        slug = p['url'].replace('/blog/', '')
        slug_map['/' + slug] = p['url']
        slug_map[slug] = p['url']

    for post in posts:
        print(f"Processing {post['filename']}...")
        with open(post['filepath'], 'r', encoding='utf-8') as f:
            soup = BeautifulSoup(f, 'html.parser')
        
        # Phase 2: Head Reconstruction
        reconstruct_head(soup, post, favicons)
        
        # Phase 3: Content Injection
        body = soup.body
        if not body:
            body = soup.new_tag('body')
            soup.append(body)
            
        # 1. Layout Sync (Nav)
        # Remove existing main nav (identified by class or position)
        # We look for the fixed header nav to replace
        for n in body.find_all('nav'):
            classes = n.get('class', [])
            if 'fixed' in classes and 'top-0' in classes:
                n.decompose()
                
        # Insert new nav at top
        body.insert(0, nav_html)
        
        # 2. Layout Sync (Footer)
        existing_footer = body.find('footer')
        if existing_footer:
            existing_footer.decompose()
        # Insert new footer at bottom
        body.append(footer_html)
        
        # 3. Smart Recommendation (at bottom of article)
        article = body.find('article')
        if article:
            # Check if recommendation already exists to avoid duplicates (optional, but good practice)
            # We will just append it. If it exists, maybe we should remove old one?
            # Let's assume we append a section with a specific ID or class
            existing_rec = article.find('div', class_='recommended-reading')
            if existing_rec:
                existing_rec.decompose()
                
            rec_div = soup.new_tag('div', attrs={'class': 'recommended-reading mt-12 pt-8 border-t border-white/10'})
            rec_title = soup.new_tag('h4', attrs={'class': 'text-xl font-bold text-white mb-6'})
            rec_title.string = "推荐阅读"
            rec_div.append(rec_title)
            
            rec_grid = soup.new_tag('div', attrs={'class': 'grid grid-cols-1 md:grid-cols-3 gap-6'})
            
            # Get 3 random OTHER posts
            other_posts = [p for p in posts if p['filename'] != post['filename']]
            recommendations = other_posts[:3] # Take first 3
            
            for rec in recommendations:
                # Article Card Structure matching blog/index.html but more compact
                card = soup.new_tag('a', href=rec['url'], attrs={'class': 'group block bg-[#151515] rounded-2xl overflow-hidden border border-white/5 hover:border-green-500/30 transition-all duration-300 hover:-translate-y-2'})
                
                # Image Section (Compact height)
                img_container = soup.new_tag('div', attrs={'class': 'relative h-40 overflow-hidden'})
                overlay = soup.new_tag('div', attrs={'class': 'absolute inset-0 bg-black/20 group-hover:bg-transparent transition z-10'})
                
                img_src = rec['image'] if rec['image'] else "https://images.unsplash.com/photo-1614680376593-902f74cf0d41?q=80&w=800&auto=format&fit=crop"
                img = soup.new_tag('img', src=img_src, alt=rec['title'], attrs={'class': 'w-full h-full object-cover transform group-hover:scale-110 transition duration-700'})
                
                # Badge
                badge_div = soup.new_tag('div', attrs={'class': 'absolute top-3 left-3 z-20'})
                badge = soup.new_tag('span', attrs={'class': 'bg-sp-green/90 backdrop-blur text-black text-[10px] font-bold px-2.5 py-0.5 rounded-full'})
                badge.string = "推荐"
                badge_div.append(badge)
                
                img_container.append(overlay)
                img_container.append(img)
                img_container.append(badge_div)
                
                # Content Section (Compact padding)
                content_div = soup.new_tag('div', attrs={'class': 'p-5'})
                
                h3 = soup.new_tag('h3', attrs={'class': 'text-lg font-bold text-white mb-2 group-hover:text-sp-green transition line-clamp-1'})
                h3.string = rec['title']
                
                p = soup.new_tag('p', attrs={'class': 'text-gray-400 text-xs line-clamp-2 mb-3'})
                p.string = rec['description']
                
                # Meta Footer
                meta_div = soup.new_tag('div', attrs={'class': 'flex items-center text-[10px] text-gray-500'})
                
                # Date
                cal_icon = soup.new_tag('i', attrs={'class': 'fa-regular fa-calendar mr-1.5'})
                date_span = soup.new_tag('span')
                date_span.string = rec['date']
                
                # Read More
                read_more = soup.new_tag('span', attrs={'class': 'text-sp-green group-hover:underline ml-auto'})
                read_more.string = "阅读 "
                arrow = soup.new_tag('i', attrs={'class': 'fa-solid fa-arrow-right ml-0.5'})
                read_more.append(arrow)
                
                meta_div.append(cal_icon)
                meta_div.append(date_span)
                meta_div.append(read_more)
                
                content_div.append(h3)
                content_div.append(p)
                content_div.append(meta_div)
                
                card.append(img_container)
                card.append(content_div)
                rec_grid.append(card)
                
            rec_div.append(rec_grid)
            article.append(rec_div)
            
        # 4. Clean Internal Links in Body
        for a in body.find_all('a'):
            href = a.get('href')
            if href:
                if not href.startswith('#') and not href.startswith(('http', 'mailto', 'tel')):
                     cleaned = clean_link(href)
                     
                     # Smart Correction for Blog Links
                     # Check if this link corresponds to a known blog post
                     if cleaned in slug_map:
                         cleaned = slug_map[cleaned]
                     elif cleaned in blog_urls:
                         pass # Already correct
                     else:
                         # If it's relative (not starting with /), it's relative to /blog/
                         if not cleaned.startswith('/'):
                             # e.g. 'post' -> '/blog/post'
                             # e.g. '../index' -> '/blog/../index' -> '/index'
                             full_path = '/blog/' + cleaned
                             cleaned = os.path.normpath(full_path)
                     
                     a['href'] = cleaned
                
        # Save
        with open(post['filepath'], 'w', encoding='utf-8') as f:
            f.write(str(soup))

def process_static_pages(nav_html, footer_html, favicons, static_files):
    """
    Process static pages like privacy.html, terms.html, refund.html, blog/index.html
    Clean links and sync nav/footer.
    """
    for file_path in static_files:
        if not os.path.exists(file_path):
            continue
            
        print(f"Processing Static Page: {file_path}...")
        with open(file_path, 'r', encoding='utf-8') as f:
            soup = BeautifulSoup(f, 'html.parser')
            
        # 1. Head Update (Favicons only for static pages, keep other meta)
        # We append favicons if not present, or replace. simpler to just append unique ones or rely on browser.
        # But to be clean, let's remove old icons and add new ones.
        head = soup.head
        if head:
            # Remove existing icons
            for icon in head.find_all('link', rel=lambda x: x and ('icon' in x or 'apple-touch-icon' in x)):
                icon.decompose()
            # Add new icons
            for icon in favicons:
                head.append(icon)
                head.append('\n')
                
            # Ensure Schema for specific pages
            basename = os.path.basename(file_path)
            if basename in ['privacy.html', 'terms.html', 'refund.html']:
                # Check if schema exists
                if not head.find('script', type='application/ld+json'):
                    schema_tag = soup.new_tag('script', type='application/ld+json')
                    
                    page_name = "Page"
                    if basename == 'privacy.html': page_name = "Privacy Policy"
                    elif basename == 'terms.html': page_name = "Terms of Service"
                    elif basename == 'refund.html': page_name = "Refund Policy"
                    
                    schema_data = {
                        "@context": "https://schema.org",
                        "@type": "WebPage",
                        "name": page_name,
                        "url": f"https://sphezu.top/{basename.replace('.html', '')}",
                        "publisher": {
                            "@type": "Organization",
                            "name": "SPhezu",
                            "logo": {
                                "@type": "ImageObject",
                                "url": "https://sphezu.top/favicon-v2.svg"
                            }
                        }
                    }
                    schema_tag.string = json.dumps(schema_data, indent=2)
                    head.append(schema_tag)
                    head.append('\n')

        # 2. Body Update
        body = soup.body
        if body:
            # Layout Sync (Nav)
            # Remove existing main nav (identified by class or position)
            for n in body.find_all('nav'):
                classes = n.get('class', [])
                # The main nav usually has 'fixed' and 'top-0'
                if 'fixed' in classes and 'top-0' in classes:
                    n.decompose()
            # Insert new nav at top
            body.insert(0, nav_html)
            
            # Layout Sync (Footer)
            # Remove existing footer
            existing_footer = body.find('footer')
            if existing_footer:
                existing_footer.decompose()
            # Insert new footer at bottom
            body.append(footer_html)
            
            # Clean Internal Links in Body
            for a in body.find_all('a'):
                href = a.get('href')
                if href:
                    if not href.startswith('#') and not href.startswith(('http', 'mailto', 'tel')):
                         cleaned = clean_link(href)
                         
                         # Special handling for blog/index.html links
                         if 'blog/index.html' in file_path:
                             # If link is just 'post-name', it might need 'blog/' prefix if we are in blog dir?
                             # Actually clean_link handles .html removal. 
                             # But if href was "spotify-free-vs-premium", clean_link returns it as is (relative).
                             # In /blog/index.html, "spotify-free-vs-premium" refers to /blog/spotify-free-vs-premium.
                             # But we want root absolute paths.
                             if not cleaned.startswith('/'):
                                 # It is relative. 
                                 # If we are in blog/index.html, it's relative to /blog/
                                 # So 'post' -> '/blog/post'
                                 cleaned = '/blog/' + cleaned
                         
                         # General relative path fix
                         if not cleaned.startswith('/'):
                             cleaned = '/' + cleaned
                             
                         a['href'] = cleaned

        # Save
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(str(soup))

def update_homepage(posts):
    """
    Updates the 'Latest Articles' or 'Guide' section in index.html
    """
    with open(INDEX_PATH, 'r', encoding='utf-8') as f:
        soup = BeautifulSoup(f, 'html.parser')
        
    # Find the container. Based on reading, it seems to be in <section id="guide"> -> grid
    guide_section = soup.find('section', id='guide')
    if guide_section:
        grid = guide_section.find('div', class_='grid')
        if grid:
            grid.clear() # Remove old cards
            
            # Add latest 3 posts
            for post in posts[:3]:
                # Create Card HTML
                # <a href="..." class="...">
                #   <div class="relative h-48 ..."> <img ...> <div absolute badge> </div> </div>
                #   <div class="p-6"> ... </div>
                # </a>
                
                card = soup.new_tag('a', href=post['url'], attrs={'class': 'group block bg-[#151515] rounded-2xl overflow-hidden border border-white/5 hover:border-green-500/30 transition-all duration-300 hover:-translate-y-2'})
                
                # Image container
                img_container = soup.new_tag('div', attrs={'class': 'relative h-48 overflow-hidden'})
                overlay = soup.new_tag('div', attrs={'class': 'absolute inset-0 bg-black/20 group-hover:bg-transparent transition z-10'})
                img = soup.new_tag('img', src=post['image'] or "https://images.unsplash.com/photo-1614680376593-902f74cf0d41?q=80&w=800", alt=post['title'], attrs={'class': 'w-full h-full object-cover transform group-hover:scale-110 transition duration-700'})
                
                # Badge (Random or fixed for now)
                badge_div = soup.new_tag('div', attrs={'class': 'absolute top-4 left-4 z-20'})
                badge = soup.new_tag('span', attrs={'class': 'bg-sp-green/90 backdrop-blur text-black text-xs font-bold px-3 py-1 rounded-full'})
                badge.string = "精选文章"
                badge_div.append(badge)
                
                img_container.append(overlay)
                img_container.append(img)
                img_container.append(badge_div)
                
                # Content container
                content_div = soup.new_tag('div', attrs={'class': 'p-6'})
                h3 = soup.new_tag('h3', attrs={'class': 'text-xl font-bold text-white mb-3 group-hover:text-sp-green transition'})
                h3.string = post['title']
                
                p = soup.new_tag('p', attrs={'class': 'text-gray-400 text-sm line-clamp-2 mb-4'})
                p.string = post['description']
                
                meta_div = soup.new_tag('div', attrs={'class': 'flex items-center text-xs text-gray-500'})
                cal_icon = soup.new_tag('i', attrs={'class': 'fa-regular fa-calendar mr-2'})
                date_span = soup.new_tag('span')
                date_span.string = post['date']
                
                read_more = soup.new_tag('span', attrs={'class': 'text-sp-green group-hover:underline ml-auto'})
                read_more.append("阅读全文 ")
                arrow = soup.new_tag('i', attrs={'class': 'fa-solid fa-arrow-right ml-1'})
                read_more.append(arrow)
                
                meta_div.append(cal_icon)
                meta_div.append(date_span)
                meta_div.append(read_more)
                
                content_div.append(h3)
                content_div.append(p)
                content_div.append(meta_div)
                
                card.append(img_container)
                card.append(content_div)
                
                grid.append(card)
    
    # Save Index
    with open(INDEX_PATH, 'w', encoding='utf-8') as f:
        f.write(str(soup))


def main():
    print("Starting Build Process...")
    
    # 1. Read Index Source
    if not os.path.exists(INDEX_PATH):
        print("Error: index.html not found!")
        return

    with open(INDEX_PATH, 'r', encoding='utf-8') as f:
        index_soup = BeautifulSoup(f, 'html.parser')
        
    nav, footer, favicons = extract_global_assets(index_soup)
    print(f"Extracted Nav, Footer, and {len(favicons)} Favicons.")
    
    # 2. Get Blog Posts
    posts = get_blog_posts()
    print(f"Found {len(posts)} blog posts.")
    
    # 3. Process Blog Posts
    process_blog_posts(nav, footer, favicons, posts)
    
    # 4. Update Homepage
    update_homepage(posts)
    
    # 5. Process Static Pages
    static_files = [
        os.path.join(PROJECT_ROOT, 'index.html'),
        os.path.join(PROJECT_ROOT, 'privacy.html'),
        os.path.join(PROJECT_ROOT, 'terms.html'),
        os.path.join(PROJECT_ROOT, 'refund.html'),
        os.path.join(PROJECT_ROOT, 'blog/index.html')
    ]
    process_static_pages(nav, footer, favicons, static_files)
    
    print("Build Complete!")

if __name__ == "__main__":
    main()
