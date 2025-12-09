"""OMDb API integration"""
import requests
from config import OMDB_API_KEY

def search_content(query):
    """Search OMDb for movies/TV shows"""
    try:
        url = f"http://www.omdbapi.com/?apikey={OMDB_API_KEY}&s={query}"
        response = requests.get(url, timeout=5)
        data = response.json()
        
        if data.get('Response') == 'True':
            return data.get('Search', [])[:10]
        return []
    except Exception as e:
        print(f"OMDb search error: {e}")
        return []

def get_details(imdb_id):
    """Get full details for a title"""
    try:
        url = f"http://www.omdbapi.com/?apikey={OMDB_API_KEY}&i={imdb_id}&plot=full"
        response = requests.get(url, timeout=5)
        data = response.json()
        
        if data.get('Response') == 'True':
            return data
        return None
    except Exception as e:
        print(f"OMDb details error: {e}")
        return None

def get_trending():
    """Get trending content (simulated with popular searches)"""
    popular = [
        "Breaking Bad", "Game of Thrones", "The Office", "Stranger Things",
        "The Crown", "Money Heist", "Dark", "Peaky Blinders",
        "Inception", "The Dark Knight", "Interstellar", "The Matrix"
    ]
    
    results = []
    for title in popular[:12]:
        search_results = search_content(title)
        if search_results:
            results.append(search_results[0])
    
    return results

def get_by_genre(genre):
    """Get content by genre (simulated)"""
    # Since OMDb doesn't have genre search, we use popular titles
    genre_queries = {
        "action": ["Mission Impossible", "John Wick", "Mad Max"],
        "comedy": ["The Office", "Friends", "Brooklyn Nine"],
        "drama": ["Breaking Bad", "The Crown", "Succession"],
        "thriller": ["Dark", "Mindhunter", "Ozark"],
        "sci-fi": ["Stranger Things", "Black Mirror", "Westworld"],
        "horror": ["The Haunting", "Midnight Mass", "Evil"]
    }
    
    queries = genre_queries.get(genre.lower(), ["Popular"])
    results = []
    
    for query in queries:
        search_results = search_content(query)
        results.extend(search_results[:3])
    
    return results[:12]