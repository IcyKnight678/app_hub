#!/bin/bash

#How to use: ./version.sh "Description of changes"
# Check if description is provided
if [ -z "$1" ]; then
  echo "Error: Please provide a description for the commit and tag."
  echo "Usage: ./version.sh \"Description of changes\""
  exit 1
fi

DESCRIPTION="$1"

# Get the latest tag
LATEST_TAG=$(git tag --sort=-v:refname | head -n 1)

if [ -z "$LATEST_TAG" ]; then
  NEW_VERSION="1.00"
else
  # Extract version number (assuming format vX.XX)
  VERSION_NUM=$(echo "$LATEST_TAG" | sed 's/^v//')
  
  # Increment version using bc
  NEW_VERSION=$(echo "$VERSION_NUM + 0.01" | bc -l | awk '{printf "%.2f", $0}')
fi

NEW_TAG="v$NEW_VERSION"

echo "Staging changes..."
git add .

echo "Committing changes with description: $DESCRIPTION"
git commit -m "$DESCRIPTION"

echo "Creating tag: $NEW_TAG with message: Version $NEW_VERSION"
git tag -a "$NEW_TAG" -m "Version $NEW_VERSION"

echo "Successfully updated to version $NEW_TAG"
