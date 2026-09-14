""" 
Slug creation and string normalization 

Creates unique slugs from company names and tenant identifiers 
into clean slugs for unique identification 
""" 

import re 

def slugify(text: str, max_length: int = 50) -> str:
    """
    Convert a string into a safe, filesystem/S3-friendly slug.
    - Lowercase
    - Replace whitespace and punctuation with a single hyphen
    - Remove non-alphanumeric characters
    - Trim hyphens from start/end
    - Truncate to max_length
    """
    if not text:
        return "default-co"
        
    text = str(text).lower()
    # Replace non-alphanumeric characters (except existing hyphens) with a hyphen
    text = re.sub(r'[^a-z0-9]+', '-', text)
    # Collapse multiple hyphens
    text = re.sub(r'-+', '-', text)
    # Trim hyphens from edges
    text = text.strip('-')
    
    if not text:
        return "default-co"
        
    return text[:max_length]