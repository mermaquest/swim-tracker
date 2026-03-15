# main.py
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import List, Optional
from datetime import date

# Import database components
from database import get_db, Swimmer, SwimTime, Event, Meet, Team, TimeStandard, StandardsType
from pydantic import BaseModel

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Pydantic models for API responses
class EventResponse(BaseModel):
    id: int
    name: str
    distance: int
    stroke: str
    course: str
    event_order: int

    class Config:
        from_attributes = True

class TeamResponse(BaseModel):
    id: int
    name: str

    class Config:
        from_attributes = True

class SwimTimeResponse(BaseModel):
    id: int
    time_seconds: float
    formatted_time: str
    age_at_meet: int
    placement: Optional[int]
    event: EventResponse
    meet_name: str
    meet_date: date

    class Config:
        from_attributes = True

class SwimmerResponse(BaseModel):
    id: int
    name: str
    birth_date: date
    gender: str
    team: Optional[TeamResponse]

    class Config:
        from_attributes = True

class SwimmerWithTimesResponse(SwimmerResponse):
    times: List[SwimTimeResponse]

# Input models for creating data
class SwimmerCreate(BaseModel):
    name: str
    birth_date: date
    team_name: Optional[str] = None
    gender: str

class SwimTimeCreate(BaseModel):
    swimmer_id: int
    event_name: str
    course: str
    formatted_time: str  # Only need this now!
    meet_name: str
    meet_date: date
    placement: Optional[int] = None

# Utility functions
def convert_time_to_seconds(time_str):
    """Convert time format MM:SS.ss to seconds"""
    if str(time_str).upper() in ['TBA', 'N/A', 'NA', '']:
        return "TBA"
    
    if ":" in str(time_str):
        parts = str(time_str).split(":")
        minutes = int(parts[0])
        seconds = float(parts[1])
        return minutes * 60 + seconds
    return float(time_str)

def get_age_group_for_standards(age, standards_type):
    """Get age group based on standards type"""
    if standards_type == "AGC":
        if age <= 10:
            return "10&U"
        else:
            return str(age)
    elif standards_type == "Senior":
        return "Open"
    else:
        if age <= 10: return "10&U"
        elif age <= 12: return "11-12"
        elif age <= 14: return "13-14"
        elif age <= 16: return "15-16"
        elif age <= 18: return "17-18"
        else: return "Senior"

# API Endpoints
@app.get("/")
def read_root():
    return {"message": "Swim Website with Database Backend!"}

@app.get("/swimmers", response_model=List[SwimmerResponse])
def get_all_swimmers(db: Session = Depends(get_db)):
    swimmers = db.query(Swimmer).all()
    return swimmers

@app.get("/swimmers/{swimmer_id}", response_model=SwimmerWithTimesResponse)
def get_swimmer(swimmer_id: int, db: Session = Depends(get_db)):
    swimmer = db.query(Swimmer).filter(Swimmer.id == swimmer_id).first()
    if not swimmer:
        raise HTTPException(status_code=404, detail="Swimmer not found")
    
    # Get swimmer's times with event and meet info
    times_query = db.query(SwimTime).filter(SwimTime.swimmer_id == swimmer_id).all()
    
    # Format times for response
    formatted_times = []
    for swim_time in times_query:
        formatted_times.append(SwimTimeResponse(
            id=swim_time.id,
            time_seconds=swim_time.time_seconds,
            formatted_time=swim_time.formatted_time,
            age_at_meet=swim_time.age_at_meet,
            placement=swim_time.placement,
            event=swim_time.event,
            meet_name=swim_time.meet.name,
            meet_date=swim_time.meet.meet_date
        ))
    
    return SwimmerWithTimesResponse(
        id=swimmer.id,
        name=swimmer.name,
        birth_date=swimmer.birth_date,
        gender=swimmer.gender,
        team=swimmer.team,
        times=formatted_times
    )

@app.get("/swimmers/{swimmer_id}/times", response_model=List[SwimTimeResponse])
def get_swimmer_times(swimmer_id: int, db: Session = Depends(get_db)):
    times = db.query(SwimTime).filter(SwimTime.swimmer_id == swimmer_id).all()
    
    formatted_times = []
    for swim_time in times:
        formatted_times.append(SwimTimeResponse(
            id=swim_time.id,
            time_seconds=swim_time.time_seconds,
            formatted_time=swim_time.formatted_time,
            age_at_meet=swim_time.age_at_meet,
            placement=swim_time.placement,
            event=swim_time.event,
            meet_name=swim_time.meet.name,
            meet_date=swim_time.meet.meet_date
        ))
    
    return formatted_times

@app.get("/events", response_model=List[EventResponse])
def get_events(course: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(Event)
    if course:
        query = query.filter(Event.course == course)
    events = query.order_by(Event.event_order).all()
    return events

@app.get("/teams", response_model=List[TeamResponse])
def get_teams(db: Session = Depends(get_db)):
    teams = db.query(Team).order_by(Team.name).all()
    return teams

@app.post("/swimmers", response_model=SwimmerResponse)
def create_swimmer(swimmer: SwimmerCreate, db: Session = Depends(get_db)):
    # Handle team
    team_id = None
    if swimmer.team_name:
        team = db.query(Team).filter(Team.name == swimmer.team_name).first()
        if not team:
            team = Team(name=swimmer.team_name)
            db.add(team)
            db.commit()
            db.refresh(team)
        team_id = team.id
    
    # Create swimmer
    db_swimmer = Swimmer(
        name=swimmer.name,
        birth_date=swimmer.birth_date,
        team_id=team_id,
        gender=swimmer.gender
    )
    db.add(db_swimmer)
    db.commit()
    db.refresh(db_swimmer)
    return db_swimmer


@app.post("/swim-times", response_model=SwimTimeResponse)
def create_swim_time(swim_time: SwimTimeCreate, db: Session = Depends(get_db)):
    # Verify swimmer exists
    swimmer = db.query(Swimmer).filter(Swimmer.id == swim_time.swimmer_id).first()
    if not swimmer:
        raise HTTPException(status_code=404, detail="Swimmer not found")
    
    # Calculate age at meet
    meet_date = swim_time.meet_date
    birth_date = swimmer.birth_date
    age_at_meet = meet_date.year - birth_date.year
    if (meet_date.month, meet_date.day) < (birth_date.month, birth_date.day):
        age_at_meet -= 1
    
    # Convert formatted time to seconds
    formatted_time = swim_time.formatted_time.strip()
    
    try:
        if ":" in formatted_time:
            parts = formatted_time.split(":")
            minutes = int(parts[0])
            seconds = float(parts[1])
            time_seconds = minutes * 60 + seconds
        else:
            time_seconds = float(formatted_time)
    except (ValueError, IndexError):
        raise HTTPException(status_code=400, detail="Invalid time format. Use MM:SS.ss or SS.ss")
    
    # Find event
    event = db.query(Event).filter(
        Event.name == swim_time.event_name,
        Event.course == swim_time.course
    ).first()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    
    # Create or get meet
    meet = db.query(Meet).filter(
        Meet.name == swim_time.meet_name,
        Meet.meet_date == swim_time.meet_date
    ).first()
    if not meet:
        meet = Meet(name=swim_time.meet_name, meet_date=swim_time.meet_date)
        db.add(meet)
        db.commit()
        db.refresh(meet)
    
    # Create swim time with calculated values
    db_swim_time = SwimTime(
        swimmer_id=swim_time.swimmer_id,
        event_id=event.id,
        meet_id=meet.id,
        time_seconds=time_seconds,  # Calculated!
        formatted_time=formatted_time,
        age_at_meet=age_at_meet,  # Calculated!
        placement=swim_time.placement
    )
    db.add(db_swim_time)
    db.commit()
    db.refresh(db_swim_time)
    
    return SwimTimeResponse(
        id=db_swim_time.id,
        time_seconds=db_swim_time.time_seconds,
        formatted_time=db_swim_time.formatted_time,
        age_at_meet=db_swim_time.age_at_meet,
        placement=db_swim_time.placement,
        event=event,
        meet_name=meet.name,
        meet_date=meet.meet_date
    )

@app.get("/cuts/{swimmer_id}")
def calculate_cuts(swimmer_id: int, standards_type: str = "Motivational", age_override: int = None, db: Session = Depends(get_db)):
    # Get swimmer
    swimmer = db.query(Swimmer).filter(Swimmer.id == swimmer_id).first()
    if not swimmer:
        raise HTTPException(status_code=404, detail="Swimmer not found")
    
    # Get personal bests only
    from sqlalchemy import func
    subquery = db.query(
        SwimTime.event_id,
        func.min(SwimTime.time_seconds).label('best_time')
    ).filter(SwimTime.swimmer_id == swimmer_id).group_by(SwimTime.event_id).subquery()
    
    best_times = db.query(SwimTime).join(
        subquery,
        (SwimTime.event_id == subquery.c.event_id) & 
        (SwimTime.time_seconds == subquery.c.best_time)
    ).filter(SwimTime.swimmer_id == swimmer_id).all()
    
    # Calculate age to use for standards
    if age_override is not None:
        age_for_standards = age_override
    else:
        today = date.today()
        age_for_standards = today.year - swimmer.birth_date.year - ((today.month, today.day) < (swimmer.birth_date.month, swimmer.birth_date.day))
    
    swimmer_age_group = get_age_group_for_standards(age_for_standards, standards_type)
    
    # Get standards type
    standards_type_obj = db.query(StandardsType).filter(StandardsType.name == standards_type).first()
    if not standards_type_obj:
        raise HTTPException(status_code=404, detail="Standards type not found")
    
    cuts_data = []
    for swim_time in best_times:
        event = swim_time.event
        event_name = f"{event.distance} {event.stroke}"
        
        # Find matching standards
        matching_standards = db.query(TimeStandard).filter(
            TimeStandard.standards_type_id == standards_type_obj.id,
            TimeStandard.event_id == event.id,
            TimeStandard.gender == swimmer.gender,
            TimeStandard.age_group == swimmer_age_group
        ).all()
        
        event_cuts = []
        for standard in matching_standards:
            if standard.is_tba:
                event_cuts.append({
                    "standard": standard.standard_name,
                    "standard_time": standard.formatted_time,
                    "standard_time_seconds": "TBA",
                    "difference_seconds": "TBA",
                    "difference_percent": "TBA",
                    "faster": False,
                    "is_tba": True
                })
            else:
                diff_seconds = swim_time.time_seconds - standard.time_seconds
                diff_percent = (diff_seconds / standard.time_seconds) * 100
                
                event_cuts.append({
                    "standard": standard.standard_name,
                    "standard_time": standard.formatted_time,
                    "standard_time_seconds": standard.time_seconds,
                    "difference_seconds": round(diff_seconds, 2),
                    "difference_percent": round(diff_percent, 2),
                    "faster": diff_seconds < 0,
                    "is_tba": False
                })
        
        # Sort cuts by standard hierarchy
        def get_sort_order(cut):
            if cut['is_tba']:
                return 999
            
            if standards_type == "Motivational":
                order = {"AAAA": 1, "AAA": 2, "AA": 3, "A": 4, "BB": 5, "B": 6}
            elif standards_type == "AGC":
                order = {"AGC": 1}
            elif standards_type == "Far Western":
                order = {"Far Westerns": 1, "Far Westerns Bonus": 2}
            elif standards_type == "Senior":
                order = {
                    "Olympic trials (2024 LCM)": 1, "Nationals": 2, "U.S. Open": 3,
                    "Summer Juniors": 4, "Winter Juniors": 5, "Futures": 6,
                    "Sectionals": 7, "Western Zone Senior Meet": 8, "Senior Open": 9, "Senior 2": 10
                }
            else:
                order = {}
            
            return order.get(cut['standard'], 999)
        
        event_cuts.sort(key=get_sort_order)
        
        cuts_data.append({
            "event": event_name,
            "course": event.course,
            "swimmer_time": swim_time.formatted_time,
            "cuts": event_cuts
        })
    
    return {
        "swimmer": swimmer.name,
        "standards_type": standards_type,
        "cuts_analysis": cuts_data
    }

@app.get("/personal-bests/{swimmer_id}")
def get_personal_bests(swimmer_id: int, db: Session = Depends(get_db)):
    """Get personal best times for a swimmer"""
    swimmer = db.query(Swimmer).filter(Swimmer.id == swimmer_id).first()
    if not swimmer:
        raise HTTPException(status_code=404, detail="Swimmer not found")
    
    # Query for personal bests
    subquery = db.query(
        SwimTime.event_id,
        func.min(SwimTime.time_seconds).label('best_time')
    ).filter(SwimTime.swimmer_id == swimmer_id).group_by(SwimTime.event_id).subquery()
    
    personal_bests = db.query(SwimTime).join(
        subquery,
        (SwimTime.event_id == subquery.c.event_id) & 
        (SwimTime.time_seconds == subquery.c.best_time)
    ).filter(SwimTime.swimmer_id == swimmer_id).all()
    
    formatted_bests = []
    for pb in personal_bests:
        formatted_bests.append({
            "event_name": pb.event.name,
            "course": pb.event.course,
            "best_time": pb.time_seconds,
            "formatted_time": pb.formatted_time,
            "meet_name": pb.meet.name,
            "meet_date": pb.meet.meet_date,
            "age_at_meet": pb.age_at_meet
        })
    
    return {
        "swimmer": swimmer.name,
        "personal_bests": formatted_bests
    }

@app.get("/progression/{swimmer_id}")
def get_time_progression(swimmer_id: int, event_name: str = None, course: str = None, db: Session = Depends(get_db)):
    """Get time progression data for charts"""
    swimmer = db.query(Swimmer).filter(Swimmer.id == swimmer_id).first()
    if not swimmer:
        raise HTTPException(status_code=404, detail="Swimmer not found")
    
    # Build query
    query = db.query(SwimTime).filter(SwimTime.swimmer_id == swimmer_id)
    
    # Filter by event if specified
    if event_name and course:
        event = db.query(Event).filter(Event.name == event_name, Event.course == course).first()
        if event:
            query = query.filter(SwimTime.event_id == event.id)
    
    # Get times ordered by date
    times = query.join(Meet).order_by(Meet.meet_date).all()
    
    # Format data for charts
    progression_data = {}
    for swim_time in times:
        event_key = f"{swim_time.event.name} ({swim_time.event.course})"
        
        if event_key not in progression_data:
            progression_data[event_key] = []
        
        progression_data[event_key].append({
            "date": swim_time.meet.meet_date.isoformat(),
            "time_seconds": swim_time.time_seconds,
            "formatted_time": swim_time.formatted_time,
            "meet_name": swim_time.meet.name,
            "age": swim_time.age_at_meet
        })
    
    return {
        "swimmer": swimmer.name,
        "progression": progression_data
    }

class TimeStandardResponse(BaseModel):
    id: int
    standard_name: str
    formatted_time: str
    time_seconds: Optional[float]
    is_tba: bool
    event: EventResponse
    gender: str
    age_group: str
    standards_type_name: str

    class Config:
        from_attributes = True

@app.get("/time-standards")
def get_time_standards(
    course: Optional[str] = None,
    gender: Optional[str] = None,
    age_group: Optional[str] = None,
    standards_type: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Get time standards with optional filtering"""
    query = db.query(TimeStandard).join(Event).join(StandardsType)
    
    if course:
        query = query.filter(Event.course == course)
    if gender:
        query = query.filter(TimeStandard.gender == gender)
    if age_group:
        query = query.filter(TimeStandard.age_group == age_group)
    if standards_type:
        query = query.filter(StandardsType.name == standards_type)
    
    # Order by event order, then by standard hierarchy
    standards = query.order_by(Event.event_order, TimeStandard.standard_name).all()
    
    formatted_standards = []
    for standard in standards:
        formatted_standards.append(TimeStandardResponse(
            id=standard.id,
            standard_name=standard.standard_name,
            formatted_time=standard.formatted_time,
            time_seconds=standard.time_seconds,
            is_tba=bool(standard.is_tba),
            event=standard.event,
            gender=standard.gender,
            age_group=standard.age_group,
            standards_type_name=standard.standards_type.name
        ))
    
    return formatted_standards

@app.get("/standards-metadata")
def get_standards_metadata(db: Session = Depends(get_db)):
    """Get available options for filtering standards"""
    # Get unique age groups
    age_groups = db.query(TimeStandard.age_group).distinct().all()
    age_groups = [ag[0] for ag in age_groups]
    
    # Get standards types
    standards_types = db.query(StandardsType.name).all()
    standards_types = [st[0] for st in standards_types]
    
    # Get courses
    courses = db.query(Event.course).distinct().all()
    courses = [c[0] for c in courses]
    
    return {
        "age_groups": sorted(age_groups),
        "standards_types": sorted(standards_types),
        "courses": sorted(courses),
        "genders": ["Male", "Female"]
    }