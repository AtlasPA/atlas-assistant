from fastapi import APIRouter, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
import uuid
import os
from supabase import create_client

# Database and core imports
from backend.database import supabase_client
from backend.models import (
    Workflow, WorkflowStep, TriggerType, ActionType,
    Task, TaskCreate, TaskUpdate,
    Project, ProjectCreate, ProjectUpdate
)
from backend.core.integrated_workflow_engine import EnhancedWorkflowEngine

# Auth import
from backend.core.auth_middleware import get_current_user

# Helper function to create user-specific Supabase client
def get_user_supabase_client(jwt_token: str):
    """Create Supabase client with user's JWT token for RLS"""
    return create_client(
        os.getenv("SUPABASE_URL"),
        os.getenv("SUPABASE_KEY"),
        options={
            "headers": {
                "Authorization": f"Bearer {jwt_token}"
            }
        }
    )

# Create API router
router = APIRouter()

# Initialize workflow engine
workflow_engine = EnhancedWorkflowEngine(supabase_client)

# Use imported models instead of local definitions
class WorkflowCreate(BaseModel):
    name: str
    description: Optional[str] = None
    trigger_type: str
    steps: List[dict]

# Health check endpoint (no auth required)
@router.get("/health")
async def health_check():
    """Public health check endpoint"""
    return {"status": "healthy", "service": "atlas-api"}

# Task endpoints (all require authentication)
@router.get("/tasks")
async def get_tasks(project_id: Optional[str] = None, user_id: str = Depends(get_current_user)):
    """Get all tasks for authenticated user, optionally filtered by project"""
    try:
        print(f"Loading tasks for user: {user_id}")  # Debug line
        
        query = supabase_client.table("tasks").select("*").eq("user_id", user_id)
        
        # Add project filter if specified
        if project_id:
            if project_id == "none":
                # Filter for tasks with no project
                query = query.is_("project_id", "null")
            else:
                # Filter for specific project
                query = query.eq("project_id", project_id)
        
        result = query.execute()
        print(f"Found {len(result.data)} tasks: {result.data}")  # Debug line
        return {"tasks": result.data}
    except Exception as e:
        print(f"ERROR loading tasks: {str(e)}")  # Debug line
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/tasks")
async def create_task(task: TaskCreate, user_id: str = Depends(get_current_user)):
    """Create a new task for authenticated user"""
    try:
        print(f"Creating task for user: {user_id}")  # Debug line
        print(f"Task data received: {task}")  # Debug line
        
        task_data = {
            "id": str(uuid.uuid4()),
            "title": task.title,
            "description": task.description,
            "due_date": task.due_date.isoformat() if task.due_date else None,
            "project_id": task.project_id,
            "completed": False,
            "user_id": user_id
        }
        
        print(f"Prepared task_data: {task_data}")  # Debug line

        result = supabase_client.table("tasks").insert(task_data).execute()
        
        print(f"Insert result: {result.data}")  # Debug line
        
        return {"task": result.data[0]}
    except Exception as e:
        print(f"ERROR creating task: {str(e)}")  # Debug line
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/tasks/{task_id}")
async def get_task(task_id: str, user_id: str = Depends(get_current_user)):
    """Get a specific task by ID"""
    try:
        result = supabase_client.table("tasks").select("*").eq("id", task_id).eq("user_id", user_id).execute()

        if not result.data:
            raise HTTPException(status_code=404, detail="Task not found")

        return {"task": result.data[0]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.put("/tasks/{task_id}")
async def update_task(task_id: str, task_data: dict, user_id: str = Depends(get_current_user)):
    """Update a specific task"""
    try:
        print(f"Updating task {task_id} with data: {task_data}")  # Debug line
        print(f"User ID from auth: {user_id}")  # Debug line
        
        # Check if task exists and belongs to user
        existing = supabase_client.table("tasks").select("*").eq("id", task_id).eq("user_id", user_id).execute()
        
        print(f"Task lookup result: {existing.data}")  # Debug line
        print(f"Number of matching tasks: {len(existing.data) if existing.data else 0}")  # Debug line

        if not existing.data:
            # Let's check if the task exists for ANY user
            any_task = supabase_client.table("tasks").select("*").eq("id", task_id).execute()
            print(f"Task exists for any user: {any_task.data}")  # Debug line
            
            raise HTTPException(status_code=404, detail="Task not found")

        # Build update data from the raw dictionary
        update_data = {}
        
        # Handle each possible field
        if "title" in task_data and task_data["title"] is not None:
            update_data["title"] = task_data["title"]
        if "description" in task_data and task_data["description"] is not None:
            update_data["description"] = task_data["description"]
        if "due_date" in task_data and task_data["due_date"] is not None:
            # Handle date conversion if needed
            if isinstance(task_data["due_date"], str):
                update_data["due_date"] = task_data["due_date"]
            else:
                update_data["due_date"] = task_data["due_date"].isoformat()
        if "completed" in task_data and task_data["completed"] is not None:
            update_data["completed"] = task_data["completed"]
        if "project_id" in task_data:
            update_data["project_id"] = task_data["project_id"]

        print(f"Processed update_data: {update_data}")  # Debug line

        if update_data:
            result = supabase_client.table("tasks").update(update_data).eq("id", task_id).eq("user_id", user_id).execute()
            
            print(f"Database update result: {result.data}")  # Debug line
            
            return {"task": result.data[0]}
        else:
            return {"task": existing.data[0]}

    except HTTPException:
        raise
    except Exception as e:
        print(f"ERROR in update_task: {str(e)}")  # Debug line
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/tasks/{task_id}")
async def delete_task(task_id: str, user_id: str = Depends(get_current_user)):
    """Delete a specific task"""
    try:
        # Check if task exists and belongs to user
        existing = supabase_client.table("tasks").select("*").eq("id", task_id).eq("user_id", user_id).execute()

        if not existing.data:
            raise HTTPException(status_code=404, detail="Task not found")

        # Delete the task
        supabase_client.table("tasks").delete().eq("id", task_id).eq("user_id", user_id).execute()
        return {"message": "Task deleted successfully"}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Project endpoints (all require authentication)
@router.get("/projects")
async def get_projects(user_id: str = Depends(get_current_user)):
    """Get all projects for authenticated user"""
    try:
        print(f"Loading projects for user: {user_id}")  # Debug line
        result = supabase_client.table("projects").select("*").eq("user_id", user_id).execute()
        print(f"Found {len(result.data)} projects: {result.data}")  # Debug line
        return {"projects": result.data}
    except Exception as e:
        print(f"ERROR loading projects: {str(e)}")  # Debug line
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/projects")
async def create_project(
    project: ProjectCreate,
    credentials: HTTPAuthorizationCredentials = Depends(HTTPBearer()),
    user_id: str = Depends(get_current_user)
):
    """Create a new project for authenticated user"""
    try:
        print(f"Creating project for user: {user_id}")  # Debug line
        print(f"Project data received: {project}")  # Debug line
        print(f"Using JWT token: {credentials.credentials[:50]}...")  # Debug line

        # Create user-specific Supabase client with their JWT token
        # This allows RLS policies to work correctly with auth.uid()
        user_supabase = get_user_supabase_client(credentials.credentials)

        project_data = {
            "id": str(uuid.uuid4()),
            "name": project.name,
            "description": project.description,
            "color": project.color,
            "user_id": user_id
        }

        print(f"Prepared project_data: {project_data}")  # Debug line

        # Use user-specific client instead of static client
        result = user_supabase.table("projects").insert(project_data).execute()

        print(f"Insert result: {result.data}")  # Debug line

        return {"project": result.data[0]}
    except Exception as e:
        print(f"ERROR creating project: {str(e)}")  # Debug line
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/projects/{project_id}")
async def get_project(project_id: str, user_id: str = Depends(get_current_user)):
    """Get a specific project by ID"""
    try:
        result = supabase_client.table("projects").select("*").eq("id", project_id).eq("user_id", user_id).execute()

        if not result.data:
            raise HTTPException(status_code=404, detail="Project not found")

        return {"project": result.data[0]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.put("/projects/{project_id}")
async def update_project(project_id: str, project_data: ProjectUpdate, user_id: str = Depends(get_current_user)):
    """Update a specific project"""
    try:
        print(f"Updating project {project_id} with data: {project_data}")  # Debug line
        
        # Check if project exists and belongs to user
        existing = supabase_client.table("projects").select("*").eq("id", project_id).eq("user_id", user_id).execute()
        
        if not existing.data:
            raise HTTPException(status_code=404, detail="Project not found")

        # Build update data, only including fields that were provided
        update_data = {}
        if project_data.name is not None:
            update_data["name"] = project_data.name
        if project_data.description is not None:
            update_data["description"] = project_data.description
        if project_data.color is not None:
            update_data["color"] = project_data.color

        print(f"Processed update_data: {update_data}")  # Debug line

        if update_data:
            result = supabase_client.table("projects").update(update_data).eq("id", project_id).eq("user_id", user_id).execute()
            
            print(f"Database update result: {result.data}")  # Debug line
            
            return {"project": result.data[0]}
        else:
            return {"project": existing.data[0]}

    except HTTPException:
        raise
    except Exception as e:
        print(f"ERROR in update_project: {str(e)}")  # Debug line
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/projects/{project_id}")
async def delete_project(project_id: str, user_id: str = Depends(get_current_user)):
    """Delete a specific project"""
    try:
        # Check if project exists and belongs to user
        existing = supabase_client.table("projects").select("*").eq("id", project_id).eq("user_id", user_id).execute()

        if not existing.data:
            raise HTTPException(status_code=404, detail="Project not found")

        # Delete the project (tasks with this project_id will have project_id set to NULL due to ON DELETE SET NULL)
        supabase_client.table("projects").delete().eq("id", project_id).eq("user_id", user_id).execute()
        return {"message": "Project deleted successfully"}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Workflow endpoints (all require authentication)
@router.get("/workflows")
async def get_workflows(user_id: str = Depends(get_current_user)):
    """Get all workflows for authenticated user"""
    try:
        result = supabase_client.table("workflows").select("*").eq("user_id", user_id).execute()
        return {"workflows": result.data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/workflows")
async def create_workflow(workflow: WorkflowCreate, user_id: str = Depends(get_current_user)):
    """Create a new workflow for authenticated user"""
    try:
        workflow_data = {
            "id": str(uuid.uuid4()),
            "name": workflow.name,
            "description": workflow.description,
            "trigger_type": workflow.trigger_type,
            "steps": workflow.steps,
            "user_id": user_id
        }

        result = supabase_client.table("workflows").insert(workflow_data).execute()
        return {"workflow": result.data[0]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/workflows/{workflow_id}/execute")
async def execute_workflow(workflow_id: str, user_id: str = Depends(get_current_user)):
    """Execute a specific workflow"""
    try:
        # Get the workflow from database
        result = supabase_client.table("workflows").select("*").eq("id", workflow_id).eq("user_id", user_id).execute()

        if not result.data:
            raise HTTPException(status_code=404, detail="Workflow not found")

        workflow_data = result.data[0]

        # Execute workflow steps directly without creating Workflow object
        execution_results = []

        # Sort steps by order
        steps = sorted(workflow_data.get("steps", []), key=lambda x: x.get("order", 0))

        for step in steps:
            step_result = await execute_workflow_step(step, user_id)
            execution_results.append({
                "step_id": step.get("id"),
                "action_type": step.get("action_type"),
                "result": step_result
            })

        return {
            "workflow_id": workflow_id,
            "execution_results": execution_results,
            "status": "completed"
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

async def execute_workflow_step(step: dict, user_id: str):
    """Execute a single workflow step"""
    action_type = step.get("action_type")
    action_data = step.get("action_data", {})

    if action_type == "create_task":
        # Create a task using the action data
        task_data = {
            "id": str(uuid.uuid4()),
            "title": action_data.get("title", "Workflow Task"),
            "description": action_data.get("description", "Created by workflow"),
            "project_id": action_data.get("project_id"),  # Allow workflow to assign project
            "completed": False,
            "user_id": user_id
        }

        # Insert the task
        result = supabase_client.table("tasks").insert(task_data).execute()
        return {"created_task": result.data[0]}

    elif action_type == "update_task":
        # Update an existing task
        task_id = action_data.get("task_id")
        update_data = action_data.get("updates", {})

        if task_id:
            result = supabase_client.table("tasks").update(update_data).eq("id", task_id).eq("user_id", user_id).execute()
            return {"updated_task": result.data[0] if result.data else None}
        else:
            return {"error": "No task_id provided for update_task action"}

    else:
        return {"error": f"Unknown action_type: {action_type}"}