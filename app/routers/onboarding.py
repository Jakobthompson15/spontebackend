"""
Onboarding API endpoints.
Handles onboarding form submission and user/location creation.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.database import get_db
from app.schemas.onboarding import OnboardingSubmitRequest, OnboardingSubmitResponse
from app.models import User, Location, AgentConfig, AgentType, AutonomyMode, SubscriptionTier
from sqlalchemy.exc import IntegrityError
import logging

router = APIRouter(prefix="/api/onboarding", tags=["Onboarding"])
logger = logging.getLogger(__name__)


@router.post("/submit", response_model=OnboardingSubmitResponse, status_code=status.HTTP_201_CREATED)
async def submit_onboarding(
    onboarding_data: OnboardingSubmitRequest,
    db: Session = Depends(get_db)
):
    """
    Submit onboarding form data.

    Creates:
    1. User account (if doesn't exist)
    2. Business location with NAP data
    3. Default agent configs (6 agents in draft mode)

    Returns:
    - user_id: UUID of created user
    - location_id: UUID of created location
    - next_steps: List of actions user should take
    """
    try:
        # Check if user already exists
        existing_user = db.query(User).filter(User.email == onboarding_data.email).first()

        if existing_user:
            # User exists, just create new location
            user = existing_user
            logger.info(f"User {user.email} already exists, adding new location")
        else:
            # Create new user
            user = User(
                email=onboarding_data.email,
                subscription_tier=SubscriptionTier.STARTER,  # Default to starter
                onboarding_completed=True
            )
            db.add(user)
            db.flush()  # Get user.id without committing
            logger.info(f"Created new user: {user.email}")

        # Parse services from newline-separated string to list
        services_list = []
        if onboarding_data.services:
            if isinstance(onboarding_data.services, str):
                services_list = [s.strip() for s in onboarding_data.services.split('\n') if s.strip()]
            else:
                services_list = onboarding_data.services

        # Create business location
        location = Location(
            user_id=user.id,
            business_name=onboarding_data.businessName,
            dba_name=onboarding_data.dbaName,
            street_address=onboarding_data.streetAddress,
            city=onboarding_data.city,
            state=onboarding_data.state,
            zip_code=onboarding_data.zipCode,
            phone_primary=onboarding_data.phone,
            phone_secondary=onboarding_data.secondaryPhone,
            website_url=onboarding_data.websiteUrl,
            cms_platform=onboarding_data.cmsPlatform,
            primary_category=onboarding_data.primaryCategory,
            services=services_list,
            brand_tone=onboarding_data.brandTone,
            blog_cadence=onboarding_data.blogCadence,
            gbp_cadence=onboarding_data.gbpCadence,
            forbidden_words=onboarding_data.forbiddenWords,
            forbidden_topics=onboarding_data.forbiddenTopics,
            primary_goal=onboarding_data.primaryGoal,
            report_frequency=onboarding_data.reportFrequency,
            report_emails=onboarding_data.reportEmails
        )
        db.add(location)
        db.flush()  # Get location.id without committing
        logger.info(f"Created location: {location.business_name} in {location.city}, {location.state}")

        # Determine autonomy mode from global setting
        autonomy_mode = AutonomyMode.DRAFT  # Default
        if onboarding_data.globalAutonomy:
            try:
                autonomy_mode = AutonomyMode(onboarding_data.globalAutonomy.lower())
            except ValueError:
                autonomy_mode = AutonomyMode.DRAFT

        # Create agent configs for all 6 agents
        agents_to_create = [
            AgentType.GBP,
            AgentType.NAP,
            AgentType.KEYWORD,
            AgentType.BLOG,
            AgentType.SOCIAL,
            AgentType.REPORTING
        ]

        for agent_type in agents_to_create:
            agent_config = AgentConfig(
                location_id=location.id,
                agent_type=agent_type,
                autonomy_mode=autonomy_mode,
                is_active=True,
                config_data={}  # Will be populated later based on agent type
            )
            db.add(agent_config)

        logger.info(f"Created {len(agents_to_create)} agent configs for location {location.id}")

        # Commit all changes
        db.commit()
        db.refresh(user)
        db.refresh(location)

        # Return success response
        return OnboardingSubmitResponse(
            success=True,
            message="Onboarding completed successfully! Check your email for next steps.",
            user_id=str(user.id),
            location_id=str(location.id),
            next_steps=[
                "Check your email for a welcome message",
                "Connect your Google Business Profile",
                "Connect your Google Search Console",
                "Connect your WordPress site (if applicable)",
                "Review your agent settings in the dashboard"
            ]
        )

    except IntegrityError as e:
        db.rollback()
        logger.error(f"Database integrity error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user with this email already exists or invalid data provided"
        )
    except Exception as e:
        db.rollback()
        logger.error(f"Error during onboarding: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"An error occurred during onboarding: {str(e)}"
        )
